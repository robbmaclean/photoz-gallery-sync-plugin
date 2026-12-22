# Implementation status

Last updated: 2026-12-22 (plugin version 0.1.0).

## Done

- [x] Project setup, docs, Copilot instructions and custom agent
- [x] Upstream v9.2.2 source review ([compatibility.md](compatibility.md))
- [x] Version-independent adapter interface, v9 adapter, factory, inert plugin for unsupported versions
- [x] Admin Center configuration and dashboard stats
- [x] Durable SQLite state, crash-safe immutable snapshots, startup recovery
- [x] HTTPS API client, contract docs + OpenAPI, mock gallery for tests
- [x] Upload queue: priorities, per-file backoff with jitter, global pause on network/auth/version errors,
      idempotent retries, archival acknowledgment verification
- [x] Metadata extraction incl. job relationships, component order, capture-time trust + same-boot correction
- [x] Revision preservation with overlap detection and gap recording
- [x] Offline share tokens (QR), late token registration, revocation never undone
- [x] Kiosk deletion → tombstone, collage deletion → job deletion, gallery deletion feed → local deletion,
      resurrection protection, bulk clear treated as local-only
- [x] Reconciliation of missed media/revisions and vanished items
- [x] Retention (disabled + dry-run by default) incl. disk pressure, protections, remote double check,
      cache and recycle cleanup, resumable operations
- [x] Automated tests: acceptance criteria with fakes + real photobooth-app 9.2.2 integration test

## Not done / next steps

- [ ] Gallery implements API v1 including the plugin additions (`PUT /media/{id}/share-token`,
      `share_token_status`, `capture_time_source`, `token_created_at*`, `deletion` in 410 bodies)
- [ ] Run [raspberry-pi-testing.md](raspberry-pi-testing.md) on the real kiosk against a staging gallery
- [ ] Enable retention in dry-run on the kiosk, review logs, then enable for real
- [ ] Switch production from Rclone to this plugin ([raspberry-pi-testing.md](raspberry-pi-testing.md#switching-from-rclone))
- [ ] Optional: use `GET /events/{id}/settings` once event-specific kiosk features exist
- [ ] Optional: propose upstream hooks that would close the limitations in [compatibility.md](compatibility.md)
