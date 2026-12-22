# Copilot instructions — photoz-gallery-sync-plugin

photobooth-app plugin (Python) that archives kiosk media to the Photoz gallery over HTTPS. Read
`docs/architecture.md`, `docs/compatibility.md` and `docs/status.md` before making changes; the original
requirements are in `docs/original-development-plan.md`.

## Permanent architectural rules

- **Offline operation is mandatory.** No network request may be a prerequisite for capturing, processing,
  editing, storing, QR generation, filter revision preservation or intentional local deletion. Network work
  happens only on the background worker (`core/engine.py`), never in hook handlers.
- Hook handlers must be fast, local-only and must never raise into photobooth-app.
- Never silently discard unarchived media. Never treat network errors or missing rows/files as archival or
  deletion confirmation. Archival requires a matching acknowledgment (identifier, role, revision, sha256).
- Never upload media covered by a tombstone again; revoked/rejected share tokens are terminal.
- Automatic retention must never create remote tombstones and stays disabled + dry-run by default.
- Do not modify photobooth-app's installed source, do not fork it, and do not write to its database.
  Read-only SQLAlchemy model queries are allowed in the adapter; deletions go through `MediacollectionService`.
- All photobooth-app version-specific code lives in `photoz_gallery_sync/adapters/` behind
  `PhotoboothAdapter`. `photoz_gallery_sync/core/` must not import `photobooth`. No version conditionals elsewhere.
- Import upstream modules lazily inside adapter methods (`photobooth.container` is not importable while plugins load).
- Prefer the standard library and packages photobooth-app already depends on (`requests`, `pydantic`,
  `SQLAlchemy`, `pluggy`). No Docker, extra services or servers on the Pi.
- Never log or commit device tokens, raw share tokens, event PINs or event photos.
- Keep it small, readable and conventional. Favor clear functions over frameworks/abstractions.

## Conventions

- Package `photoz_gallery_sync`, entry module `photoz_gallery_sync.py` exposes `PhotozGallerySync`
  (required by photobooth-app discovery). Relative imports inside the package.
- UUIDs are stored/sent as canonical lowercase hyphenated strings (`core.util.normalize_uuid`).
- Timestamps: UTC ISO 8601 with `Z` (`core.util.to_iso`). Time comes from the engine's `Clock`, never directly
  from `datetime.now()` in the store, so tests can control it.
- The gallery API contract is `docs/api-contract.md` + `docs/openapi.yaml`; keep `tests/mock_gallery.py`,
  `core/api_client.py` and both docs consistent when changing it.
- Line length 150; `ruff check .` and `ruff format --line-length 150 photoz_gallery_sync tests` must pass.

## Testing

- `python -m pytest` runs the fast suite (fakes in `tests/fakes.py`, real HTTP mock gallery).
- With photobooth-app installed in the venv, `tests/test_photobooth_v9_integration.py` runs against the real
  v9 code (discovery from `./plugins/`, real hooks, DB). Run it for any adapter change.
- Every adapter must pass `tests/adapter_contract.py`.
- Test failure paths (offline, auth, conflicts, crashes, restarts), not just success.

## Keeping context current

When you change behavior, update in the same change: `docs/status.md` (done/remaining),
`docs/decisions.md` (new non-obvious decisions), `docs/compatibility.md` (versions/upstream findings),
the API contract docs, and this file or `.github/agents/photoz-gallery-sync.agent.md` if a rule changes.
