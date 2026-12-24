# Architecture

## Overview

```
Raspberry Pi: photobooth-app 9.2.2 in its pipx venv (systemd user service, cwd ~/photobooth-data)
 └─ site-packages/photoz_gallery_sync_plugin/   ← this repo's wheel, injected with pipx
     (entry point group "photobooth11" → photoz_gallery_sync_plugin.photoz_gallery_sync_plugin)
     photoz_gallery_sync_plugin.py          entry: PhotozGallerySyncPlugin = factory.plugin_class(version)
     adapters/                              ── everything photobooth-app-version specific ──
       photobooth_adapter.py                PhotoboothAdapter (ABC, version independent)
       adapter_factory.py                   version detection + selection, compatibility policy (VERIFIED_VERSIONS)
       photobooth_v9_adapter.py             PhotoboothV9Adapter: DB/model queries, delete, cache, state
       photobooth_v9_plugin.py              pluggy hookimpls + Admin Center stats (thin, delegates)
       photobooth_v9_config.py              Admin Center config (pydantic BaseConfig)
       inert_plugin.py                      registered on unsupported versions (no hooks)
       single_instance.py                   rejects a second registration (duplicate ./plugins/ copy)
     core/                                  ── version independent, no photobooth imports ──
       engine.py                            SyncEngine: hook handlers + background worker
       store.py                             durable SQLite state + versioned schema migrations
       snapshots.py                         immutable file snapshots (crash-safe)
       api_client.py                        HTTPS client for the gallery API v1
       retention.py                         local retention planning
       tokens.py / clock.py / settings.py / models.py / util.py

~/photobooth-data/photoz-gallery-sync/      plugin-owned state (0700), never touched by pipx
    state.sqlite                            WAL, synchronous=FULL (0600)
    snapshots/                              immutable copies awaiting upload
~/photobooth-data/config/plugin_photoz_gallery_sync.json   Admin Center config incl. device token (0600)
```

## Packaging and distribution

- Pure-Python wheel `photoz_gallery_sync_plugin-<version>-py3-none-any.whl` (hatchling), dependency
  `photobooth-app>=9,<10` (major version only, D23), no other runtime dependencies. Built and tested in Docker (`docs/development.md`).
- Installed with `pipx inject` into photobooth-app's existing venv from the static index
  `https://packages.robbmaclean.com/python/simple/` using `--isolated --no-index --find-links=<project page>` so
  pip can neither consult other indexes nor change photobooth-app (D18). Uninstall uses `--leave-deps` (D19).
- photobooth-app discovers it through the `photobooth11` entry point; the entry module imports only
  version-independent code, so a changed photobooth-app cannot break discovery.
- Versions come from Git (GitVersion + Conventional Commits, D24); nothing is stored in the repository. Every push to
  `main` builds and tests once, publishes that file to the static index over SSH (`tools/publish_python_index.py`,
  D20), then tags the commit `vX.Y.Z` and attaches the wheel to the GitHub Release. Manual runs on other branches publish
  pre-releases (`X.Y.ZrcN` / `X.Y.Z.devN+branch`) to the index only, installable by exact version (D25).

## Data flow

1. **Capture / edit (app thread, local only).** photobooth-app commits the media row, then calls
   `collection_files_added` / `collection_files_updated` with file paths. The engine:
   - looks the path up via the adapter (read-only SQLAlchemy query on `Mediaitem`),
   - upserts the item in `media` (identifiers, job, type, visibility, capture time + clock trust, boot id),
   - snapshots the file: processed files are **copied** (v9 overwrites them in place on edits), camera
     originals are **hard-linked** (never rewritten in v9; survives app deletion/bulk clear),
   - re-reads the revision after copying; if it changed, the snapshot is discarded and a revision gap is
     recorded instead of risking a mislabeled revision,
   - for a gallery-visible item, creates its share token if it has none yet (so the first upload carries the hash),
   - inserts an upload row (`files`) and wakes the worker. No network access.
2. **QR code (app thread, local only).** `get_share_links` returns `<base>/share/<token>`. The token is
   created (256-bit, URL-safe) and committed before it is returned; it is stable per media item. For a collage,
   animation or multicamera job photobooth-app presents (and asks for the QR code of) the finished composite item.
3. **Worker (one background thread).** Each cycle:
   - startup recovery (finish/remove `.partial` snapshots, re-queue `rejected`),
   - periodic reconciliation (every `sync_interval_seconds`): finds items/revisions not queued, marks
     vanished items `missing` (never treated as deletions), re-applies tombstones to restored items,
   - applies pending local deletions through the application (`delete_item`),
   - network (skipped while paused): push kiosk tombstones → upload queue (priority: visible processed,
     hidden processed, originals; per-file backoff with jitter; the item's unregistered token hash rides along) →
     register late share tokens (exact retry of an archived file) → pull the
     gallery deletion feed (periodic),
   - applies newly learned deletions, then retention (periodic, if enabled).
4. **Deletion hook.** `collection_files_deleted` fires after the row is gone, so the engine resolves the
   path from its own `media` table. If a plugin-initiated deletion is in progress for the item, it is
   ignored (no feedback loop). Otherwise it is an intentional kiosk deletion: a `deletions` row
   (`origin=kiosk`, `remote=pending`) is written, related uploads are cancelled, and a collage/animation/
   multicamera deletion is widened to the whole job (remaining items deleted through the app).

## Durable state (`state.sqlite`)

| Table | Purpose |
|---|---|
| `media` | filename ↔ identifier ↔ job mapping, capture metadata, latest snapshotted revision, local state (`present`/`missing`/`deleted`), event |
| `files` | upload queue + archive ledger: one row per processed revision / original content, status `pending`/`archived`/`conflict`/`rejected`/`lost`/`cancelled`, archive sequence and time |
| `share_tokens` | raw token (local only), hash, created time + clock trust, registration status (`unregistered`/`registered`/`revoked`/`rejected`, last two terminal) |
| `deletions` | every deletion intent with `origin` (`kiosk`/`gallery`/`retention`), `scope`, local and remote status. Tombstones = kiosk/gallery origins |
| `meta` | deletion feed cursor, archive sequence counter, `schema_version` and `min_reader_version` (D17) |
| `events` | event info returned by upload acknowledgments |
| `revision_gaps` | revisions that could not be preserved (`overlapping_edit`, `not_observed`, `file_missing` — the last is cleared if the file reappears and is snapshotted) |

## Failure handling

- Hooks catch every exception; the photo booth never sees plugin errors.
- Network errors pause the network part with capped backoff; new media wakes the worker immediately.
- 401/403 pause 10 min; 426/unsupported pause 1 h; 409 is terminal per file; 410 applies a tombstone.
- Archival requires a matching acknowledgment (`status`, identifier, role, revision, sha256).
- Crash windows are covered by: atomic snapshot protocol, transactional cursor updates, resumable deletion
  rows, and reconciliation. See [compatibility.md](compatibility.md) for the remaining upstream limitations.

## Retention (disabled + dry-run by default)

A capture job is removable when every item is known, every processed latest revision and original is
archived, no file is pending/conflicted/rejected/lost, the app revision equals the archived revision, the
job is not the newest job, not active (state machine), and not touched in the last 15 minutes.
Normal mode also requires the grace period, measured only with a synchronized clock at archive time and now.
Under disk pressure (`free < max(min GiB, % of size)`), eligible jobs are removed oldest-archived-first
regardless of grace until enough space is free. Before deleting, the gallery is asked (`GET /media`) and a
definite mismatch vetoes removal. Immediately before each item is deleted, the processed file on disk is
re-hashed and must equal the archived hash of its current revision (catches an edit that overwrote the file
but has not committed yet); otherwise the whole operation is aborted. Interrupted retention operations only
resume while retention is enabled (not dry-run) and the job is not protected. Removal uses the app's delete
mechanism, then deletes the item's cache files and (for retention only) recycle-bin copies of archived
originals. Retention never creates tombstones.

## Concurrency

- Hook threads and the worker share one `Store` (SQLite connection guarded by an `RLock`, explicit
  `BEGIN IMMEDIATE` transactions).
- Snapshot creation, startup snapshot recovery and the worker's "snapshot missing" verdict are serialized by
  one snapshot lock, so the worker never sees a recorded-but-not-yet-finalized snapshot as lost.
- Deletions issued by the plugin are tracked in an in-memory set of identifiers while the app's delete call
  runs; only hooks for those identifiers are treated as plugin-initiated. Every other deletion hook is a
  user (kiosk) deletion.
- Store updates on failed uploads only touch rows that are still `pending`, so a concurrent cancellation wins.
- Uploads per cycle are bounded (25 files / 180 s) so deletion sync is never starved.
- On stop, resources are only closed after the worker thread has exited.
