
# GallerySync — Photo Booth Integration Plugin

## 1. Project objective

Create a lightweight, reliable, maintainable Python plugin named GallerySync for the open-source photobooth-app application.

GallerySync will replace photobooth-app's built-in Rclone synchronizer with a purpose-built integration that communicates with my existing online photo gallery application using an authenticated HTTPS REST API.

The gallery application is hosted at:

https://urldefense.com/v3/__https://photoz.robbmaclean.com__;!!C8mu0vCj!crpnIob-7N0lJWaKT9E9PoNMvzKqGlkhlcZKt7Z3HleCaV0PL7craYRNui4F7DvNrDRt0L1u6ebdIAJ8vOk$ 

The photo booth should behave like a dedicated appliance that requires virtually no operator intervention.

The expected operator workflow is:

- Plug in the photo booth.
- Take photographs.
- Allow synchronization to happen automatically.
- Shut down the Raspberry Pi safely.
- Put the photo booth away until the next event.

No event configuration, manual synchronization, QR code configuration or routine media management should be necessary.

## 2. Project initialization and agent instructions

This is a new project. There is not currently a repository or custom development agent for it.

- Initialize an appropriately structured Git repository.
- Use `gallerysync` as the proposed project/plugin name.
- Create a useful README covering installation, configuration, testing, development and troubleshooting.
- Save this original development plan in the repository, for example under `docs/original-development-plan.md`.
- Create a custom GitHub Copilot development agent appropriate for this project.
- Create repository-level Copilot instructions.
- Maintain documentation describing the architecture, important decisions, supported photobooth-app versions, shared API contract, implementation status and remaining work.
- Keep the custom agent and repository instructions updated as development progresses so future Copilot sessions can resume development without requiring the original conversation.
- Never commit device credentials, API tokens, real share tokens, event PINs or private event photographs.

Favor simple, readable, conventional Python over elaborate frameworks or unnecessary abstractions.

## 3. Target environment

The initial target environment is:

- Raspberry Pi 4B with 2GB RAM.
- 64GB microSD card.
- Raspberry Pi OS 64-bit, Debian 13 Trixie.
- Python 3.13.5.
- photobooth-app 9.2.2 installed through pipx.
- Chromium running in kiosk mode.
- photobooth-app running as a systemd user service.
- Application working directory: `~/photobooth-data`.
- Application available at `https://urldefense.com/v3/__http://localhost:8000__;!!C8mu0vCj!crpnIob-7N0lJWaKT9E9PoNMvzKqGlkhlcZKt7Z3HleCaV0PL7craYRNui4F7DvNrDRt0L1u6ebdxLymNDw$ `.

Multiple independently configured photo booths may eventually upload to the same gallery.

The kiosk may remain unplugged for weeks or months between events and may have unreliable or nonexistent internet access during events.

Official upstream references:

https://urldefense.com/v3/__https://photobooth-app.org/__;!!C8mu0vCj!crpnIob-7N0lJWaKT9E9PoNMvzKqGlkhlcZKt7Z3HleCaV0PL7craYRNui4F7DvNrDRt0L1u6ebdzkmVfqk$ 

https://urldefense.com/v3/__https://github.com/photobooth-app/photobooth-app/tree/v9.2.2__;!!C8mu0vCj!crpnIob-7N0lJWaKT9E9PoNMvzKqGlkhlcZKt7Z3HleCaV0PL7craYRNui4F7DvNrDRt0L1u6ebdqvP-wkg$ 

Inspect the actual v9.2.2 source code before implementing integration points. Do not assume that documentation for newer versions applies.

## 4. Permanent architectural requirements

Add these principles to the repository's agent instructions.

### Offline operation is mandatory

The photo booth must ALWAYS support completely offline operation.

No gallery API request, remote authentication request, event lookup, upload, remote configuration request or other network operation may be a prerequisite for taking, processing, editing or locally storing photographs.

QR code generation, filter revision preservation and intentional local deletion must also support offline operation.

Network-dependent operations must recover automatically when connectivity returns.

### Reliability and simplicity

- Keep the plugin as small and maintainable as reasonably possible.
- Prefer Python's standard library and dependencies already available in photobooth-app.
- Avoid Docker, additional databases requiring separate servers, unnecessary system services and additional infrastructure on the Pi.
- Use a background worker for network communication.
- Never perform synchronous network requests from capture, editing or QR generation hooks.
- Do not modify photobooth-app's installed source code.
- Do not fork photobooth-app unless a genuinely unavoidable limitation is identified and discussed first.
- Fail safely if synchronization or compatibility checks fail.
- Never silently discard unarchived media.
- Preserve existing photo booth functionality.
- Never expose device credentials in guest-facing URLs.

## 5. Native plugin architecture

Implement GallerySync using photobooth-app's native Python plugin architecture.

The intended installed location is:

    ~/photobooth-data/plugins/gallerysync/

Use the native plugin lifecycle and configuration mechanisms.

Prefer configuration through photobooth-app's existing Admin Center.

Investigate and verify the following upstream integration points:

- Plugin discovery and initialization.
- Application startup and shutdown hooks.
- `collection_files_added`
- `collection_files_updated`
- `collection_files_deleted`
- `get_share_links`
- Capture-job state machine hooks, including `sm_after_transition`.
- Existing media collection services.
- Existing media deletion mechanisms.

Known upstream behavior in v9.2.2:

- Collection-added hooks execute after the corresponding media database record is committed.
- Collection-updated hooks execute after processing finishes and the updated media record is committed.
- Collection-deleted hooks execute after the database record and corresponding media files have been deleted.
- The collection hooks receive file paths rather than complete media objects.
- The QR share-link hook receives the media identifier, revision and local file path.
- The share-link hook returns fully constructed URLs.
- Individual media deletion does not automatically delete the remaining items associated with a collage.
- Bulk collection clearing does not emit the individual file-deletion hooks.

Verify these findings during implementation.

## 6. Version-specific adapter architecture

All integration with version-specific photobooth-app functionality must be isolated behind a version-independent interface.

Suggested structure:

    gallerysync/
        adapters/
            photobooth_adapter.py
            photobooth_v9_adapter.py
            adapter_factory.py

Suggested types:

- `PhotoboothAdapter`: version-independent abstract interface or protocol.
- `PhotoboothV9Adapter`: implementation for photobooth-app major version 9.
- `PhotoboothAdapterFactory`: selects the appropriate implementation.

The adapter should encapsulate version-specific behavior including:

- Plugin hook signatures and integration.
- Media metadata retrieval.
- File-to-media-item lookup.
- Capture-job relationships.
- Application processing and editing state.
- Media deletion.
- Cache management associated with media deletion.
- QR code integration.
- Configuration and lifecycle differences.

Keep the core upload queue, HTTP client, retention policy, share-token generation and synchronization business logic independent of photobooth-app internals.

Detect the installed photobooth-app version automatically at startup.

Select the appropriate adapter through a factory or dependency-injection mechanism.

Major version 9 is the first supported version. Version 9.2.2 is the specifically verified target. Do not assume every version within the major release is automatically compatible.

Provide adapter contract tests and version compatibility checks.

For unsupported versions:

- Disable incompatible integration functionality safely.
- Do not interfere with ordinary photo booth operation.
- Preserve queued uploads and plugin state.
- Never perform automatic media deletion.

Do not scatter version-specific conditional statements throughout the application.

## 7. Media metadata

Use photobooth-app's existing identifiers and metadata rather than attempting to infer media relationships from filenames or image dimensions.

Important properties:

- `id`: stable individual media identifier, also called `identifier`.
- `job_identifier`: shared identifier for items belonging to the same capture job.
- `revision`: revision counter for a media item.
- `media_type`: image, collage, animation, video or other supported media type.
- `created_at`: original capture timestamp.
- `show_in_gallery`: whether the item should appear independently in the main gallery.
- `captured_original`: camera-original file path, when applicable.
- `processed`: processed media file path.

Normalize UUID representations consistently.

Prefer official APIs and supported integration interfaces wherever possible.

The public REST API in v9.2.2 exposes some media metadata but does not expose `job_identifier` or `captured_original`. Its gallery listing also excludes hidden collage component images.

Use existing internal Python services where appropriate, including the media collection service and its `get_items_relto_job` functionality.

Use photobooth-app's SQLAlchemy models for narrowly scoped read-only queries where the existing services are insufficient, such as looking up media by file path.

Avoid raw SQLite queries when possible.

Never directly modify photobooth-app's database as a routine integration mechanism.

## 8. Collages and related media

A four-photo collage typically consists of:

- Four individual media items with `show_in_gallery=false`.
- Four camera-original images.
- Four individually processed images.
- One finished collage with `show_in_gallery=true`.
- A shared `job_identifier` across all five media items.

Upload all relevant media and associated metadata.

The gallery must be able to identify the finished collage and its related component images directly from this metadata.

Do not rely on timestamps, filename proximity or image dimensions to determine collage relationships.

Preserve component ordering using reliable upstream information where available, with a deterministic fallback based on capture order.

Support other media types, including animations and videos, without assuming every uploaded file is a JPEG.

## 9. Filter revisions and immutable snapshots

Physical testing has confirmed the following photobooth-app behavior:

- Applying a filter preserves the individual media identifier.
- Applying a filter preserves the job identifier.
- Applying a filter increments the revision number.
- The processed filename remains unchanged.
- The processed file contents are overwritten.
- The camera-original file remains unchanged.
- The identifiers are not present in the tested image filenames or recognizable image metadata.

The gallery must preserve every completed, committed processed revision.

Therefore, a queue containing only a reference to the original processed filename is insufficient.

When a completed media revision is created or updated:

- Retrieve its metadata.
- Preserve an immutable snapshot of that revision before a subsequent edit can overwrite it.
- Durably record its upload task.
- Perform the actual network upload asynchronously.

Camera-original images should only need to be uploaded once per media item and content version.

Avoid repeatedly uploading or duplicating unchanged camera originals.

Ensure snapshots cannot silently become associated with the wrong revision during overlapping edits.

Do not create revisions for temporary filter previews that have not been committed.

Investigate concurrency and interruption behavior carefully. If the native hooks are insufficient to guarantee preservation of every committed revision, document that limitation and identify the narrowest maintainable solution rather than pretending the guarantee exists.

## 10. Persistent synchronization queue

Implement a lightweight durable queue, preferably using SQLite owned by the plugin.

Store plugin state separately from photobooth-app's database.

Suggested location:

    ~/photobooth-data/gallerysync/
        queue.sqlite
        pending/

The queue should support:

- Pending uploads.
- Immutable revision snapshots.
- Media metadata.
- Original-image archival status.
- Durable archival acknowledgments.
- Intentional deletion requests.
- Filename-to-identifier mappings.
- Photo share tokens and registration status.
- Remote deletion synchronization cursor.
- Retry state.
- Local retention operations and their intent.

The plugin must recover after:

- Internet outages.
- Interrupted uploads.
- Application crashes.
- Unexpected process termination.
- Raspberry Pi shutdown.
- Extended periods unplugged.

Use bounded concurrency, request timeouts and retry backoff with jitter.

Prioritize finished visible media so guests can retrieve their main photo as quickly as possible.

Do not allow failed uploads to block unrelated uploads indefinitely.

Make upload retries idempotent.

Perform safe startup reconciliation to discover media or revisions not successfully queued.

Never upload a deleted item again merely because an old upload task or backup remains.

## 11. Shared REST API contract

This contract must remain consistent with the gallery application's implementation.

Persist it as a version-controlled document, preferably including an OpenAPI specification.

The integration API version is independent of the photobooth-app version.

Base URL:

    https://urldefense.com/v3/__https://photoz.robbmaclean.com/api/v1/__;!!C8mu0vCj!crpnIob-7N0lJWaKT9E9PoNMvzKqGlkhlcZKt7Z3HleCaV0PL7craYRNui4F7DvNrDRt0L1u6ebdInyKdWc$ 

Use HTTPS and device-specific authentication:

    Authorization: Bearer <device-api-token>

Device credentials are separate from guest share tokens, event PINs and administrator sessions.

### POST /api/v1/media

Upload one immutable media file and its associated metadata using multipart/form-data.

Include a JSON metadata part and a binary file part.

Metadata includes:

- `device_id`
- `photobooth_version`
- `identifier`
- `job_identifier`
- `revision`
- `media_type`
- `show_in_gallery`
- `captured_at` in ISO 8601 format
- `capture_time_trusted`
- `file_role`: `original` or `processed`
- `filename`
- `content_type`
- `byte_size`
- `sha256`
- `photo_share_token_hash`, when applicable
- Component ordering information, when available.

Use cryptographically secure SHA-256 content verification.

For processed files, the immutable identity is the combination of media identifier, file role and revision.

For original files, deduplicate unchanged content using the media identifier, file role and content hash rather than treating each processed revision as a new original.

Validate device ownership and detect conflicting identifiers or conflicting immutable revisions.

A successful response must confirm that the file and metadata have been durably stored and verified.

Example response:

    {
      "status": "archived",
      "identifier": "media-uuid",
      "revision": 1,
      "file_role": "processed",
      "sha256": "content-hash",
      "event_created": false,
      "event": {
        "id": "immutable-event-id",
        "name": "Event name",
        "slug": "2026-12-22",
        "settings": {}
      }
    }

The gallery automatically determines event membership and creates events when necessary.

An exact retry must return a successful archival acknowledgment without creating a duplicate.

Conflicting content for an existing immutable revision must produce a conflict response rather than silently overwrite it.

A tombstoned item or capture job must produce a machine-readable terminal deletion response, such as HTTP 410, and must not be republished.

A successful HTTP response alone is insufficient to authorize local deletion. Verify the archival acknowledgment and matching file identity/hash.

### GET /api/v1/media/{identifier}

Return the authenticated device's archival status for the media item, including:

- Associated event ID.
- Archived original files and hashes.
- Archived processed revisions and hashes.
- Current deletion status.
- Relevant share-token registration status.

Used for reconciliation, interrupted-upload recovery and archival verification.

### POST /api/v1/deletions

Submit an intentional deletion.

Include:

- Unique idempotent operation identifier.
- Device identifier.
- Deletion scope: `media` or `job`.
- Media identifier or job identifier, as appropriate.

The gallery must persist a tombstone before acknowledging successful deletion.

Repeated deletion requests must be safe.

### GET /api/v1/deletions

Retrieve applicable deletion records using an opaque, persistent synchronization cursor.

Support pagination.

Return deletion operation identifiers, target identifiers, scope and the next cursor.

The plugin must persist its cursor only after applicable deletion operations have been safely processed or durably queued.

Do not rely on timestamps as the synchronization cursor.

### GET /api/v1/events/{event_id}/settings

Return authorized event metadata and event-specific integration settings.

Include the immutable event ID, current name, canonical slug and supported settings.

The plugin must not depend on this endpoint for capture, editing, QR generation or other offline functionality.

Unknown settings must be safely ignored.

Event PINs are not required by the plugin and should not be returned by default.

### General API requirements

- Use a consistent, documented machine-readable error format.
- Distinguish authentication failures, unsupported versions, retryable failures, immutable-content conflicts and intentional deletions.
- Validate actual installed photobooth-app version.
- Do not treat network errors as deletion confirmations.
- Do not treat missing files as proof of successful archival.
- Support delayed and out-of-order uploads.
- Maintain backwards compatibility within the integration API version where practical.

## 12. QR code generation and photo share tokens

The plugin should generate cryptographically random photo share tokens locally.

Use at least 256 bits of secure randomness and URL-safe encoding.

A photo's QR share token must remain stable across filter revisions and application restarts.

Persist the token before exposing its QR code.

Associate it with the media identifier and register its SHA-256 hash with the gallery as part of media synchronization.

The gallery should not need to store the raw token.

The QR URL must be exactly this conceptual format:

    https://urldefense.com/v3/__https://photoz.robbmaclean.com/share/*7Bshare_token*7D__;JSU!!C8mu0vCj!crpnIob-7N0lJWaKT9E9PoNMvzKqGlkhlcZKt7Z3HleCaV0PL7craYRNui4F7DvNrDRt0L1u6ebdQocy-uw$ 

The only dynamic value required is the share token.

Do not include:

- Event slug.
- Event ID.
- Event PIN.
- Media filename.
- Media identifier.
- Revision.
- Device credentials.

The gallery resolves the token to the appropriate event and photo.

QR generation must work completely offline.

Do not make an API request to create or discover an event before generating a QR code.

Always generate photo share tokens, regardless of the gallery's current event sharing policy.

The gallery determines what access a token grants.

The plugin must not implement guest authentication or event-sharing policy.

Share tokens do not expire by default.

The gallery supports explicit token revocation. Do not automatically re-register or resurrect a revoked token during upload retries.

Coordinate registration semantics with the gallery so that previously issued offline tokens cannot bypass emergency revocation. Delayed token registration must be conservatively handled when the gallery cannot establish whether a token predates a relevant revocation. Media uploads must still succeed independently of rejected token registration.

## 13. Event management

The online gallery is the sole authority for event creation, event membership, event PINs, event slugs and event sharing settings.

The plugin must not create event definitions.

The gallery automatically creates events using its existing event date-range behavior.

The plugin supplies trustworthy capture metadata where available and accepts the event assignment returned by the gallery.

Preserve capture timestamps across delayed uploads.

Identify timestamps that may be unreliable because the Raspberry Pi booted without network time synchronization.

Do not silently assign uncertain timestamps a fabricated trustworthy value.

Persist returned event information if useful for future event-specific kiosk features.

Event information must never be required for ordinary offline operation.

## 14. Intentional deletion and tombstones

Support intentional deletion in both directions.

### Deletion initiated on the photo booth

Preserve photobooth-app's existing guest-facing delete functionality.

When a user intentionally deletes a photo:

- Record a durable deletion intent.
- Cancel related pending uploads.
- Prevent the deleted media from being reintroduced by queued files.
- Synchronize a tombstone to the gallery.
- Perform appropriate local deletion using application-aware mechanisms.

Deleting a finished collage should delete its entire capture job, including associated original images, component media and revisions.

Deleting an ordinary individual photo should delete that media item and its associated versions and original.

Because the upstream deletion hook fires after the database record is removed, maintain a persistent mapping between filenames, identifiers and job identifiers.

Investigate the crash window between native deletion and recording the tombstone.

Do not assume that a missing database row automatically proves an intentional deletion.

If a reliable pre-deletion integration point is necessary, isolate it in the version-specific adapter and discuss any upstream limitations before introducing fragile interception or patching.

### Deletion initiated in the online gallery

Retrieve deletion records from the gallery automatically.

Apply applicable deletions to local media, queue entries and pending snapshots.

Use application-aware local deletion.

Prevent deletion feedback loops.

The gallery's tombstones must prevent previously deleted items from reappearing, even after retries or restoration of an older microSD backup.

### Automatic local cleanup

Automatic retention deletion must never create a remote deletion tombstone.

Persist and distinguish deletion intent before invoking application deletion mechanisms.

Differentiate:

- Intentional kiosk deletion.
- Gallery-requested deletion.
- Automatic local retention.
- Administrative bulk local cleanup.

Treat native bulk collection clearing as local-only, not as a request to delete the online archive.

Investigate safeguards against accidentally bulk-clearing unarchived media.

## 15. Automatic local media retention

The gallery is the authoritative permanent archive.

The Raspberry Pi is temporary working storage.

Implement configurable automatic retention:

- Default grace period: 24 hours after successful archival.
- Minimum available disk space: 5 GiB or 15% of the media filesystem capacity, whichever is greater.
- Under disk pressure, reclaim older verified archived media before the normal grace period when safe.
- Protect actively displayed, edited, captured or processed media.
- Protect complete capture jobs until all required original files and processed revisions are archived.
- Do not delete unverified or pending media merely because it is old.
- Do not depend on unreliable system time for destructive retention decisions.

Retention must account for:

- Camera originals.
- Processed images.
- Collages and related components.
- Animations and videos.
- Plugin revision snapshots.
- Database records.
- Associated thumbnails and caches.
- Recycle files created by application deletion.
- Interrupted cleanup operations.

Use the application's supported deletion mechanisms and version-specific adapter.

Do not blindly delete files from the application media directory.

Implement resumable, idempotent cleanup so an interrupted deletion does not leave permanently inconsistent state.

Remove acknowledged plugin-owned temporary snapshots when they are no longer required.

Handle orphaned files conservatively. Only delete files proven to be disposable or already archived, or belonging to intentionally deleted media. Age alone is not sufficient evidence.

If storage becomes critically low and no media is eligible for deletion, fail safely rather than sacrificing unarchived photographs.

Provide a dry-run retention mode.

Automatic destructive retention must be disabled by default until explicitly enabled after successful testing.

## 16. Configuration

Expose a small, practical set of configuration options, preferably through the existing Admin Center.

Suggested options:

- Enable GallerySync.
- Gallery base URL.
- Device ID.
- Device API token.
- Synchronization interval, initially 60 seconds for periodic reconciliation.
- Local retention grace period, initially 24 hours.
- Minimum free disk space.
- Enable automatic local retention.

New media uploads should be attempted immediately rather than waiting for the periodic reconciliation interval.

Store credentials securely with restrictive permissions.

Never log credentials or raw share tokens.

Avoid exposing settings that duplicate responsibilities owned by the gallery.

## 17. Installation and migration

Provide a simple installation procedure for the existing pipx-based photobooth-app installation.

Do not require globally installed Python dependencies.

Support installation into the native plugin directory.

Document a straightforward uninstall and rollback procedure.

Do not automatically disable the native Rclone synchronizer merely by installing GallerySync.

Test GallerySync against a development or staging gallery before switching production synchronization.

Provide instructions for deliberately transitioning from Rclone to GallerySync after successful validation.

Avoid simultaneously sending destructive synchronization operations to the production gallery through both systems.

## 18. Acceptance criteria

Provide automated tests wherever practical and documented Raspberry Pi integration tests.

Verify at minimum:

- Single-photo uploads include complete metadata.
- Four-photo collages retain reliable relationships.
- Hidden component photos are uploaded.
- Original images are not unnecessarily duplicated.
- Applying filters preserves immutable revision history.
- Rapid consecutive edits do not mislabel revisions.
- Multiple revisions created offline upload correctly later.
- QR codes generate without internet access.
- QR tokens remain stable across revisions and restarts.
- Delayed uploads do not depend on event pre-creation.
- Invalid credentials do not prevent photo capture.
- Failed and interrupted uploads retry safely.
- Repeated uploads do not create duplicates.
- Pending operations survive restart and shutdown.
- Intentional kiosk deletion propagates to the gallery.
- Intentional gallery deletion propagates to the kiosk.
- Collage deletion removes the complete capture job.
- Deleted photos cannot be resurrected by old queues or backups.
- Token revocation cannot be undone by an upload retry.
- Automatic local retention preserves remotely archived photos.
- Unarchived media is never deleted by retention.
- Active captures and edits are protected.
- Bulk local clearing does not delete the remote archive.
- Interrupted deletion and cleanup recover safely.
- Unsupported photobooth-app versions fail safely.
- The native Rclone synchronizer can be replaced without breaking ordinary kiosk functionality.

Test failure conditions, not just successful uploads.

## 19. Development approach

Begin by inspecting the official photobooth-app v9.2.2 source.

Establish the project, custom agent, repository instructions and documentation.

Implement the version-independent architecture and v9 adapter.

Implement and test the persistent queue and API client using a mock gallery API.

Implement metadata extraction, immutable revision preservation and QR token generation.

Implement intentional deletion and synchronization reconciliation.

Implement local retention last, after upload and deletion behavior has been verified.

Keep destructive features disabled until acceptance testing succeeds.

Document any upstream limitations that prevent the intended guarantees.

Keep the repository's custom agent, original plan, API contract, architectural decisions and implementation status current throughout development.

Do not unnecessarily broaden this project into general Raspberry Pi operating system maintenance. System log retention, OS housekeeping, service reliability, update policies and appliance backups will be handled separately.
