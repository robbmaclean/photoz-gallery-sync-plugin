# Decision log

Short records of decisions that are not obvious from the code. Newest last.

### D1 — Name and layout
Project/repo: `photoz-gallery-sync-plugin`. photobooth-app v9 discovers user plugins as
`./plugins/<pkg>/<pkg>.py` and instantiates `<pkg>.title().replace("_", "")`, so the Python package is
`photoz_gallery_sync` and the class `PhotozGallerySync`. The entry module selects the implementation per version.

### D2 — Hook implementations live in the version-specific layer
pluggy matches hook implementations by method/argument names, so hook signatures are version specific.
`photobooth_v9_plugin.py` contains the thin hookimpl class; the core engine receives plain `Path`/`str` values.

### D3 — Lazy upstream imports
The plugin module is imported while `photobooth.plugins` is still loading; importing `photobooth.container`
at that time is circular. The v9 adapter imports upstream modules inside methods.

### D4 — Snapshots: copy processed, hard-link originals
v9 `encode()` overwrites the processed file in place, so revisions must be copied synchronously in the
hook (local disk I/O only). Camera originals are written once by rename and never modified, so a hard link
is free and protects against app deletion and bulk clear. Copy is the fallback if linking fails.

### D5 — Never mislabel a revision
After copying, the engine re-reads the revision. If it changed, the copy may contain newer content and is
discarded; a `revision_gaps` row records the loss. Preferring a gap over a mislabeled revision follows the
plan ("snapshots cannot silently become associated with the wrong revision").

### D6 — Missing rows are not deletions
A media item that disappears without the plugin seeing an intentional deletion (bulk clear, crash between
upstream DB delete and hook, manual removal) is marked `missing`. Pending uploads continue from snapshots and
no tombstone is sent. Losing a deletion is recoverable (delete in the gallery); losing a photo is not.

### D7 — Late share-token registration endpoint
QR links are usually requested before the upload finishes, so a token often exists only after the first
upload. Added `PUT /media/{id}/share-token` (with token creation time and clock trust) to the contract.
Revoked/rejected are terminal locally.

### D8 — Retention ordering without trusting time
Removal order uses a monotonically increasing archive sequence, not timestamps. The grace period requires a
synchronized clock both at archive time and now; disk-pressure removal does not depend on time at all.

### D9 — Requests over urllib
`requests` is already a photobooth-app dependency (no new install) and makes multipart uploads simple.

### D10 — Single worker thread
Uploads run one at a time on one thread (bounded concurrency = 1). Simplest reliable option on a Pi 4 over
event Wi-Fi; per-file backoff keeps a failing file from blocking others.

### D11 — Upstream warning filter
v9's `PathType` lacks `cache_ok`, so our read-only path queries trigger a SQLAlchemy warning. The v9 adapter
adds a filter for that exact message only.

### D12 — Don't change photobooth-app settings
The plugin reports (logs + Admin Center stats) photobooth-app settings that conflict with its guarantees,
such as `share.check_link_connection`, but never changes them.

### D13 — Unverified 9.x versions
Only versions in `VERIFIED_VERSIONS` run by default. Other 9.x releases require
`advanced.allow_unverified_photobooth_version`. Other majors get the inert plugin (no hooks).

### D14 — Identify plugin-initiated deletions by in-flight identifier
upstream calls the deletion hook synchronously inside `delete_item`, so the plugin marks an identifier as
"being deleted by the plugin" only for the duration of its own call. A pending deletion row is not enough:
a guest deleting a photo while a retention operation is waiting must still produce a tombstone.

### D15 — Retention re-verifies content, not just revision numbers
The filter router overwrites the processed file before committing the new revision, so revision equality
alone cannot prove the local file is archived. Retention re-hashes the file right before each deletion.
