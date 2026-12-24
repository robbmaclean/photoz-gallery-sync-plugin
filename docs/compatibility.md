# Compatibility and upstream findings

## Supported photobooth-app versions

| Version | Install (wheel dependency) | Runtime |
|---|---|---|
| 9.2.2 | **Allowed** (`photobooth-app>=9,<10`) | **Tested**: runs. Covered by integration and package lifecycle tests against the real package. |
| 9.0.0, 9.1.0, 9.2.0, 9.2.1 | **Allowed** | Runs with a dashboard warning; retention off unless `advanced.allow_retention_on_untested_photobooth_version`. Install, registration and start checked with the built wheel for each; full behavior only tested on 9.2.2. |
| future 9.x | **Allowed** | Same as above. If a hook signature changed incompatibly, the inert plugin is registered instead (photobooth-app keeps running); if models/services changed, the plugin disables itself at start with the reason on its card. |
| other majors (e.g. 8.x, 10.x) / not detectable | Refused by pip (`ResolutionImpossible`, verified with 8.7.0) | If photobooth-app is changed to another major after installing: `InertPlugin` is registered (no hooks). Plugin state on disk is untouched. |

The policy lives in one place in code (`VERIFIED_VERSIONS` / `SUPPORTED_MAJORS` in `adapters/adapter_factory.py`) and
is mirrored by the wheel dependency in `pyproject.toml`; a unit test fails if they disagree. To verify a new version
follow [development.md](development.md#changing-supported-photobooth-app-versions).

Independent version concepts: plugin version (SemVer from Git tags + Conventional Commits, never stored in the repository), supported photobooth-app major (9), verified
photobooth-app versions (9.2.2), gallery integration API (v1), and photobooth-app's plugin entry point group name
(`photobooth11` — a name, not a version).

At startup the v9 adapter also verifies (`compatibility_problems()`): hook names and argument names,
`Mediaitem`/`Cacheditem` columns, and `MediacollectionService` methods. Any problem disables the plugin
with the reason shown in the Admin Center dashboard.

## Verified v9.2.2 behavior (source inspected at tag `v9.2.2`)

| Topic | Finding (file) |
|---|---|
| Hook signatures across 9.x | Same hooks and arguments in 9.0.0–9.2.2 except `get_share_links`: `revision` exists only since 9.2.1. pluggy rejects an implementation that requires an argument the spec lacks (registration error stops photobooth-app), so the plugin omits `revision`. |
| Plugin discovery | `plugins/__init__.py`: `ENTRY_POINT_GROUP = "photobooth11"`; every entry point value in that group is imported with `importlib.import_module`, then every package in `./plugins/` (appended to `sys.path`) as `<name>.<name>`. For each module, `<last name part>.title().replace("_", "")` is instantiated (only `AttributeError` is caught: plugin skipped) and registered with pluggy under the module name. A duplicate name makes pluggy raise and a missing `<name>.<name>` module raises during import; both stop photobooth-app (see D22). Verified against the installed 9.2.2 package and by the package lifecycle test. |
| Lifecycle | `PluginManagerService.__init__` calls `init`; `start`/`stop` are called from the container. The plugin manager starts **before** the media collection service, and `container.reload()` (after config changes) calls `stop` then `start` again. |
| Config | Plugins expose `self._config` (a `BaseConfig`); `list_configurable_plugins()` shows it in the Admin Center; JSON stored in `config/plugin_<name>.json` with secrets in plain text (plugin restricts the file to 0600). |
| `collection_files_added` | `MediacollectionService.add_item`: DB commit, then hook with `[processed]` (priority −1 visible / +1 hidden), then a second call with `[captured_original]` (+2). |
| `collection_files_updated` | `update_item`: DB commit (a `before_update` listener increments `revision`), then hook with `[processed]`. The filter router overwrites the processed file **before** `update_item`. |
| `collection_files_deleted` | `delete_item`: DB delete, files deleted (original moved to `recycle/` by default), then hook with `[processed]`. If moving the original fails, the hook is **not** called. |
| Bulk clear | `clear_all()` deletes all rows, media files, tmp and cache without any hook. |
| `get_share_links` | Called by `GET /api/share/download/{id}` with `(processed path, id, revision)`; returns full URLs; results of all plugins are flattened. |
| Link check | `share.check_link_connection` (default **true**) HEAD/GETs every link before showing it and hides links whose server is unreachable or answers ≥ 500. |
| State machine | `sm_*` hooks receive `source`, `target`, `event`, `mediaitem_type`, `mediaitem=None`; final state is `finished`. |
| Jobs | Collage/animation/multicamera: phase-1 items (`media_type="image"`, `show_in_gallery` = `show_individual_captures_in_gallery`, default false, filename suffix `_hidden`) are added first in capture order, then the composite item; all share `job_identifier`. `get_items_relto_job` returns them newest first (adapter re-sorts by `rowid`). |
| Collage deletion | Deleting the composite deletes only that item. |
| Cache | `Cacheditem` rows reference `mediaitems.id` without cascade; deleting media leaves cache rows and files behind. |
| REST API | Public list excludes `show_in_gallery=false` items and does not expose `job_identifier` or `captured_original`, so the adapter uses read-only SQLAlchemy model queries. |
| Timestamps | `created_at` is SQLite `CURRENT_TIMESTAMP` (UTC, naive). |

## Verified packaging behavior (pipx 1.7.1 on Debian Trixie, pip 26)

| Topic | Finding |
|---|---|
| `pipx inject` | Installs into the existing venv; fails cleanly if the venv does not exist; with `--no-index --find-links` and an unsatisfied photobooth-app requirement (other major) it fails with `ResolutionImpossible` and changes nothing. |
| Extra indexes | With `--index-url` and an extra index from `/etc/pip.conf` (Raspberry Pi OS: piwheels), pip replaces photobooth-app to satisfy the pin. Hence `--no-index` (D18). |
| `pipx inject --force … --upgrade` / `==X.Y.Z` | Upgrades / downgrades only the plugin. |
| `pipx uninject` | Also uninstalls dependencies, i.e. photobooth-app. Use `--leave-deps` (D19). |
| `pipx reinstall photobooth-app` | Reinstalls photobooth-app from its original spec and re-injects the plugin with the recorded spec and pip args. |
| `pipx install --force photobooth-app==<version>` | Restores photobooth-app and keeps injected packages. |

## Known limitations (cannot be fully solved from a plugin without patching upstream)

1. **Overlapping edits.** The filter router writes the processed file before committing. If edit B
   overwrites the file after edit A wrote it but before A's commit/hook, A's snapshot contains B's pixels.
   The plugin detects the case where B has already committed when A's snapshot finishes (records an
   `overlapping_edit` gap instead of mislabeling) but cannot detect B overwriting the file earlier. On the
   kiosk, edits come from one touchscreen, so this requires two near-simultaneous filter requests.
   Narrowest upstream fix: a hook before the processed file is overwritten, or writing to a temp file and
   renaming during `update_item`.
2. **Deletion crash window.** Upstream deletes the row and files before calling the hook. A crash (or a
   failure moving the original to `recycle/`) in between loses the deletion intent; the item becomes
   `missing` and is still uploaded. Delete it in the gallery. Narrowest fix: a pre-delete hook upstream.
3. **Bulk clear safeguards.** `clear_all` cannot be intercepted. Unarchived media survives because the
   plugin holds snapshots of every unarchived revision and original until acknowledged.
4. **Missed hooks while disabled.** Reconciliation only sees the current revision of each item;
   intermediate revisions created while the plugin was disabled are recorded as `not_observed` gaps.
   If an item's processed file is gone from disk (removed outside photobooth-app), its current revision is
   recorded once as a `file_missing` gap (one log warning); reconciliation keeps checking and uploads it if
   the file is restored. The camera original is still uploaded if present.
5. **Orphaned upstream cache rows.** The plugin deletes cache *files* of deleted media but does not modify
   photobooth-app's database, so orphaned `cacheditems` rows remain (as they do upstream).
6. **Retention vs. a simultaneous edit.** Retention re-hashes each file immediately before calling
   `delete_item`, but an edit that starts writing in the few milliseconds between the hash and the delete
   cannot be excluded without an upstream lock. Retention skips running jobs, the newest job and anything
   touched in the last 15 minutes, which makes this practically unreachable; it stays disabled by default.
