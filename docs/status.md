# Implementation status

Last updated: 2026-12-22 (unreleased; the first release from `main` will be `1.0.0`).

## Done

- [x] Project setup, docs, Copilot instructions and custom agent
- [x] Upstream v9.2.2 source review ([compatibility.md](compatibility.md))
- [x] Version-independent adapter interface, v9 adapter, factory, inert plugin for unsupported versions
- [x] Admin Center configuration and dashboard stats
- [x] Durable SQLite state, crash-safe immutable snapshots, startup recovery, versioned schema migrations
- [x] HTTPS API client, contract docs + OpenAPI, mock gallery for tests
- [x] Upload queue: priorities, per-file backoff with jitter, global pause on network/auth/version errors,
      idempotent retries, archival acknowledgment verification
- [x] Metadata extraction incl. job relationships, component order, capture-time trust + same-boot correction
- [x] Revision preservation with overlap detection and gap recording (incl. `file_missing`, warned once per revision)
- [x] Offline share tokens (QR), late token registration, revocation never undone
- [x] Kiosk deletion → tombstone, collage deletion → job deletion, gallery deletion feed → local deletion,
      resurrection protection, bulk clear treated as local-only
- [x] Reconciliation of missed media/revisions and vanished items
- [x] Retention (disabled + dry-run by default) incl. disk pressure, protections, remote double check,
      cache and recycle cleanup, resumable operations; off by default on untested photobooth-app versions
- [x] Installation requires only the photobooth-app major version (`>=9,<10`); install + start checked on 9.0.0–9.2.2
- [x] Addendum 1: wheel packaging with `photobooth11` entry point, exact photobooth-app pin, duplicate
      registration guard, Docker dev environment, pipx lifecycle test, static index publisher,
      CI and release workflows, README/docs restructure
- [x] Automatic versioning: GitVersion 7 + Conventional Commits, version injected at build time, every `main`
      build released and tagged `vX.Y.Z`; scenarios checked with GitVersion 7.0.2 in a scratch repository
- [x] Manual pre-releases from any branch (`X.Y.ZrcN` / `X.Y.Z.devN+branch`) published to the package index;
      install-by-exact-version and upgrade-to-production verified with pipx
- [x] Automated tests: acceptance criteria with fakes, real photobooth-app 9.2.2 integration, publisher,
      and real pipx package lifecycle (all passing in Docker on Windows x86-64)

## Not yet verified / next steps

- [ ] Create the GitHub repository `robbmaclean/photoz-gallery-sync-plugin`, push, and confirm CI passes
      (the amd64 and emulated arm64 jobs have not run on GitHub yet)
- [ ] One-time package repository setup ([package-repository-setup.md](package-repository-setup.md)) and first
      release from `main` (`1.0.0`); the SSH publishing step, the tagging step and the post-publish verification have
      not run on GitHub/DreamHost yet
- [ ] Gallery implements API v1 including the plugin additions (`PUT /media/{id}/share-token`,
      `share_token_status`, `capture_time_source`, `token_created_at*`, `deletion` in 410 bodies)
- [ ] Run [raspberry-pi-testing.md](raspberry-pi-testing.md) on the real kiosk against a staging gallery
      (incl. install from the package repository and the Admin Center menu label)
- [ ] Enable retention in dry-run on the kiosk, review logs, then enable for real
- [ ] [Switch production from Rclone](migration-from-rclone.md)
- [ ] Try the Docker workflow and the dev container on macOS
- [ ] Choose a license
- [ ] Optional: use `GET /events/{id}/settings` once event-specific kiosk features exist
- [ ] Optional: propose upstream hooks that would close the limitations in [compatibility.md](compatibility.md)
