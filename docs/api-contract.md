# Photoz gallery integration API — v1 contract

This contract is shared between **photoz-gallery-sync-plugin** (this repo) and the Photoz gallery
application. Keep it consistent with the gallery's implementation. The machine-readable version is
[openapi.yaml](openapi.yaml). The integration API version (`v1`) is independent of the photobooth-app version.

Items marked **(plugin addition)** were added while implementing the plugin and must be implemented
by the gallery as well (see [decisions.md](decisions.md)).

## Basics

- Base URL: `https://photoz.robbmaclean.com/api/v1/`
- HTTPS only. Device authentication: `Authorization: Bearer <device-api-token>`.
- Device credentials are separate from guest share tokens, event PINs and administrator sessions.
- The client sends `X-Photobooth-Version` and `X-Plugin-Version` headers (also in `User-Agent`).
- Identifiers (`identifier`, `job_identifier`) are lowercase, hyphenated UUID strings.
- Timestamps are ISO 8601 in UTC (`2026-12-22T18:00:00Z`).

### Error format

Every non-2xx response uses:

```json
{ "error": { "code": "immutable_conflict", "message": "human readable", "retryable": false } }
```

| HTTP | `code` examples | Plugin behavior |
|---|---|---|
| 401 / 403 | `authentication_failed`, `device_mismatch`, `device_disabled` | Pause all sync for 10 min. Capture unaffected. |
| 409 | `revision_conflict`, `identifier_conflict` | Upload: keep snapshot, mark `conflict`, stop retrying. |
| 410 | `media_deleted`, `job_deleted` | Terminal tombstone: cancel uploads and apply the deletion locally. |
| 426 or `unsupported_*` | `unsupported_client_version`, `unsupported_photobooth_version` | Pause sync for 1 h. |
| 408, 425, 429, 5xx, or `retryable: true` | `temporarily_unavailable` | Retry with exponential backoff + jitter; `Retry-After` honored. |
| other 4xx | `validation_failed`, `checksum_mismatch`, `media_not_found` | Mark `rejected`, keep snapshot; re-queued on next plugin start. |

Network errors are **never** treated as deletion confirmations or archival.

## POST /media — upload one immutable file

`multipart/form-data` with two parts:

- `metadata`: JSON (`application/json`)
- `file`: the binary content

Metadata fields:

| Field | Type | Notes |
|---|---|---|
| `device_id` | string | Must match the authenticated device. |
| `photobooth_version` | string | Installed photobooth-app version, e.g. `9.2.2`. |
| `plugin_version` | string | **(plugin addition)** |
| `identifier` | uuid | Media item id. |
| `job_identifier` | uuid | Shared by all items of one capture job (collage + components). |
| `revision` | int | Processed revision. For originals: revision at the time the original was first seen (informational). |
| `media_type` | string | `image`, `collage`, `animation`, `video`, `multicamera` (unknown values must be accepted). |
| `show_in_gallery` | bool | `false` for hidden collage components. |
| `captured_at` | datetime or null | Capture timestamp from photobooth-app. |
| `capture_time_trusted` | bool | `false` if the Pi clock was not NTP-synchronized. |
| `capture_time_source` | string | **(plugin addition)** `device_clock_synchronized`, `device_clock_unsynchronized`, `corrected_after_sync`, `unknown`. |
| `component_index` | int or null | 0-based capture order for non-composite items of a job; `null` for collage/animation/multicamera items. |
| `file_role` | string | `processed` or `original`. |
| `filename` | string | Local filename (informational). |
| `content_type` | string | MIME type; not every file is JPEG. |
| `byte_size` | int | Must equal the file part length. |
| `sha256` | hex string | Must equal the SHA-256 of the file part. |
| `photo_share_token_hash` | hex string | Optional. SHA-256 of the raw share token. |
| `token_created_at` / `token_created_at_trusted` | datetime / bool | **(plugin addition)** Sent with `photo_share_token_hash` so the gallery can judge registrations that may predate a revocation. |

Identity and idempotency:

- Processed file identity: `(identifier, "processed", revision)`. Same hash again → success (no duplicate).
  Different hash → `409 immutable_conflict` (never overwrite).
- Original file identity: `(identifier, "original", sha256)`. Unchanged originals are deduplicated.
- The gallery validates device ownership and conflicting identifiers (e.g. same `identifier` with a different `job_identifier`).
- Items or jobs with a tombstone → `410` with a body that includes the deletion:
  `{"error": {...}, "deletion": {"operation_id": "...", "scope": "media|job", "target_identifier": "..."}}`.
  Tombstoned media must never be republished.

Success (`200` or `201`) — returned only after the file and metadata are durably stored and verified:

```json
{
  "status": "archived",
  "identifier": "media-uuid",
  "job_identifier": "job-uuid",
  "revision": 1,
  "file_role": "processed",
  "sha256": "content-hash",
  "byte_size": 123456,
  "duplicate": false,
  "event_created": false,
  "event": { "id": "immutable-event-id", "name": "Event name", "slug": "2026-12-22", "settings": {} },
  "share_token": { "status": "registered" }
}
```

The plugin treats the upload as archived **only if** `status == "archived"` and `identifier`, `file_role`,
`sha256` (and `revision` for processed files) match what was sent. `share_token.status` is `none` (no hash sent),
`registered` (the QR link works), `revoked` or `rejected` (both terminal for the plugin). `200` with
`duplicate: true` answers an exact retry; it still registers a `photo_share_token_hash` it carries.

Share token registration (no separate endpoint):

- The hash travels with an upload of the item the QR code was shown for. The gallery binds a hash to the first item
  that carried it and rejects it for any other item, so the plugin sends a token only with its own item's uploads.
- The plugin creates the token of every gallery-visible item when the item is added (before its first upload is
  queued), so the first upload — for a collage, animation or multicamera item usually its only one — carries it.
- A token that only exists after all files of its item were archived (e.g. the add hook was missed) is registered by
  an exact retry of an archived file, read from the unchanged local file.

The gallery determines event membership (and creates events) from its own date-range rules. The plugin never creates events.

## GET /media/{identifier}

Archival status for the authenticated device:

```json
{
  "identifier": "media-uuid",
  "event_id": "immutable-event-id",
  "files": [
    { "file_role": "processed", "revision": 0, "sha256": "..." },
    { "file_role": "original", "sha256": "..." }
  ],
  "deleted": false,
  "share_token_status": "registered"
}
```

`404 media_not_found` if unknown. Used by the plugin as a second check before local retention removes media.

## POST /deletions

```json
{ "operation_id": "uuid", "device_id": "booth-1", "scope": "media", "identifier": "uuid" }
```

`scope` is `media` (one item: all revisions + original) or `job` (all items of a capture job).
The gallery persists the tombstone before answering `200 {"status": "tombstoned", "operation_id": "..."}`.
Repeated requests with the same `operation_id` return the same success. Deletion of unknown targets
still records the tombstone (the upload may arrive later and must then get `410`).

## GET /deletions?cursor=&limit=

```json
{
  "deletions": [ { "operation_id": "...", "scope": "media", "target_identifier": "uuid", "deleted_at": "..." } ],
  "next_cursor": "opaque",
  "has_more": false
}
```

- The cursor is opaque and persistent (not a timestamp). Omit `cursor` to start from the beginning.
- Includes deletions originated by this device (the plugin ignores operation IDs it already knows, preventing feedback loops).
- The plugin persists `next_cursor` in the same transaction that records the deletions.

## GET /events/{event_id}/settings

```json
{ "id": "immutable-event-id", "name": "Event name", "slug": "2026-12-22", "settings": {} }
```

Unknown settings are ignored. Event PINs are not returned. The plugin never depends on this endpoint for
capture, editing, QR generation or other offline functionality (currently it only stores event info from upload acknowledgments).

## Share URLs

QR codes encode exactly `https://photoz.robbmaclean.com/share/{share_token}`:

- `share_token`: 32 random bytes (256 bits), URL-safe base64 (43 chars), generated offline on the Pi.
- Stable per media item across revisions and restarts; persisted before the QR code is shown.
- Only `sha256(token)` (hex) is sent to the gallery. No event, media id, filename, revision or credentials in the URL.
- Tokens do not expire by default; the gallery decides what a token grants and may revoke it.
- The gallery should answer `GET/HEAD /share/{unknown-token}` with a status `< 500` (e.g. a friendly
  "photo is on its way" page) because photobooth-app's optional link check hides links that answer `>= 500`.
