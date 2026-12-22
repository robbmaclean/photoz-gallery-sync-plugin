# Compatibility and upstream findings

## Supported photobooth-app versions

| Version | Status | How it is handled |
|---|---|---|
| 9.2.2 | **Verified** | Runs. Covered by `tests/test_photobooth_v9_integration.py` against the real package. |
| other 9.x | Unverified | Disabled unless `advanced.allow_unverified_photobooth_version` is enabled. Compatibility checks still run. |
| other majors / not detectable | Unsupported | `InertPlugin` is registered (no hooks). Plugin state on disk is untouched. |

To verify a new version: install it in a venv, run the full test suite (including the integration test),
run the Raspberry Pi checklist in [raspberry-pi-testing.md](raspberry-pi-testing.md), then add the version
to `VERIFIED_VERSIONS` in `adapters/adapter_factory.py` and update this table.

At startup the v9 adapter also verifies (`compatibility_problems()`): hook names and argument names,
`Mediaitem`/`Cacheditem` columns, and `MediacollectionService` methods. Any problem disables the plugin
with the reason shown in the Admin Center dashboard.

## Verified v9.2.2 behavior (source inspected at tag `v9.2.2`)

| Topic | Finding (file) |
|---|---|
| Plugin discovery | `plugins/__init__.py`: `sys.path.append("./plugins/")`; every package in `./plugins/` is imported as `<name>.<name>` and `<Name>` (title case, `_` removed) is instantiated and registered with pluggy. |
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
5. **Orphaned upstream cache rows.** The plugin deletes cache *files* of deleted media but does not modify
   photobooth-app's database, so orphaned `cacheditems` rows remain (as they do upstream).
6. **Retention vs. a simultaneous edit.** Retention re-hashes each file immediately before calling
   `delete_item`, but an edit that starts writing in the few milliseconds between the hash and the delete
   cannot be excluded without an upstream lock. Retention skips running jobs, the newest job and anything
   touched in the last 15 minutes, which makes this practically unreachable; it stays disabled by default.
