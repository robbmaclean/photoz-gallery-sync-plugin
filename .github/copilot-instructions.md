# Copilot instructions — photoz-gallery-sync-plugin

photobooth-app plugin (Python wheel) that archives kiosk media to the Photoz gallery over HTTPS.
`README.md` is the primary entry point. Read `docs/architecture.md`, `docs/compatibility.md`, `docs/development.md`
and `docs/status.md` before making changes. Requirements: `docs/original-development-plan.md` and
`docs/development-plan-addendum-1-packaging.md` (packaging, Docker, distribution, documentation).

## Repository identity

- Project, repository, wheel and package index name: **photoz-gallery-sync-plugin** (with a *z*; the addendum's
  `photos-...` spelling was overruled by the owner). Import package: `photoz_gallery_sync_plugin`.
- GitHub owner: **`robbmaclean`** (`https://github.com/robbmaclean/photoz-gallery-sync-plugin`). **Never use the
  account `robbmacleanhsi` anywhere in this repository** (URLs, badges, docs, config, commit metadata examples).
- Commits use the repo-local identity `Robb MacLean <robb@robbmaclean.com>`. Never use the owner's work email here.
- **All GitHub access for this project goes through the `github-personal` SSH host alias** (the owner's personal
  account): the remote is `git@github-personal:robbmaclean/photoz-gallery-sync-plugin.git`. Never change it to
  `github.com`/HTTPS or push, fetch or clone through any other host alias or credential. The `gh` CLI and GitHub MCP
  tools on this machine may be signed in as `robbmacleanhsi`: do not use them for this project unless
  `gh auth status` shows `robbmaclean` as the active account. Otherwise read public data (workflow runs, jobs,
  annotations, releases, tags) anonymously via `https://api.github.com/repos/robbmaclean/photoz-gallery-sync-plugin/...`
  and ask the owner for anything that needs authentication (e.g. job logs).
- Every push to `main` publishes a release; push only when the owner asked for it or a fix to a failed release run is needed.

## Permanent architectural rules

- **Offline operation is mandatory.** No network request may be a prerequisite for capturing, processing,
  editing, storing, QR generation, filter revision preservation or intentional local deletion. Network work
  happens only on the background worker (`core/engine.py`), never in hook handlers. The package repository is
  needed only to install/upgrade.
- Hook handlers must be fast, local-only and must never raise into photobooth-app.
- Never silently discard unarchived media. Never treat network errors or missing rows/files as archival or
  deletion confirmation. Archival requires a matching acknowledgment (identifier, role, revision, sha256).
- Never upload media covered by a tombstone again; revoked/rejected share tokens are terminal.
- Automatic retention must never create remote tombstones, stays disabled + dry-run by default and is never active
  when photobooth-app compatibility is uncertain.
- Do not modify photobooth-app's installed source, do not fork it, and do not write to its database.
  Read-only SQLAlchemy model queries are allowed in the adapter; deletions go through `MediacollectionService`.
- All photobooth-app version-specific code lives in `photoz_gallery_sync_plugin/adapters/` behind
  `PhotoboothAdapter`. `photoz_gallery_sync_plugin/core/` must not import `photobooth`. No version conditionals elsewhere.
- The entry module and `adapters/adapter_factory.py` import no photobooth code at module level; upstream modules are
  imported lazily (`photobooth.container` is not importable while plugins load).
- Prefer the standard library and packages photobooth-app already depends on (`requests`, `pydantic`,
  `SQLAlchemy`, `pluggy`). No new runtime dependencies; the wheel must stay pure Python (`py3-none-any`).
- Persistent state (`~/photobooth-data/photoz-gallery-sync/`, `config/plugin_photoz_gallery_sync.json`) lives outside
  the package and must survive upgrades, rollbacks and uninstall. Schema changes need a migration in `core/store.py`
  (bump `SCHEMA_VERSION`; raise `MIN_READER_VERSION` only for incompatible changes). Never reset the queue or
  regenerate device credentials or share tokens on upgrade.
- Never log or commit device tokens, raw share tokens, event PINs, deployment keys or event photos.
- Keep it small, readable and conventional. Favor clear functions over frameworks/abstractions.

## Packaging, installation and releases

- Distribution: a standard wheel built with hatchling from `pyproject.toml`, discovered natively through
  photobooth-app v9's entry point group **`photobooth11`** (verified in 9.2.2; not `photobooth.plugins`).
- The wheel declares only the photobooth-app **major** version: `photobooth-app>=9,<10` (owner requirement; do not
  pin more narrowly unless absolutely necessary). It mirrors `SUPPORTED_MAJORS` in `adapters/adapter_factory.py` (a test
  keeps them in sync). `VERIFIED_VERSIONS` lists tested releases; other releases of the major run with a warning and
  retention off by default. Hook implementations must only use arguments every release of the major provides
  (e.g. `get_share_links` has no `revision` before 9.2.1); `hookimpl_mismatches()` registers the inert plugin
  instead of letting pluggy crash photobooth-app.
- Operators use native pipx commands only (no custom installers), into photobooth-app's existing pipx venv:
  `pipx inject … --pip-args="--isolated --no-index --find-links=<project page>"`; uninstall with
  `pipx uninject --leave-deps …`. These commands must never upgrade/downgrade photobooth-app or change its
  dependencies; compatibility is validated by pip before anything changes. Never add unattended upgrades or
  automatic restarts.
- **Versioning:** no version number is ever committed (not in `pyproject.toml`, code, docs or badges). GitVersion 7
  (`GitVersion.yml`) computes SemVer in CI from `vX.Y.Z` tags + Conventional Commits; CI passes `APP_VERSION` to the
  build and `hatch_build.py` stamps it into the wheel only. Every push to `main` is a release: test → build → publish
  to `https://packages.robbmaclean.com/python/simple/` (general-purpose package domain; Python under `/python/` only)
  → tag `vX.Y.Z` (automatically, never by hand) → GitHub Release. Published versions are immutable and never deleted.
  Manual runs on other branches publish pre-releases to the package index only (never tagged, never GitHub
  Releases): `X.Y.ZrcN` on `release/*`/`hotfix/*`, otherwise `X.Y.Z.devN+branch` (N = workflow run number). They are
  installed only by exact version; the normal install/upgrade commands must never pick up pre-releases.
- **Commit messages use Conventional Commits** and choose the type deliberately — it sets the next version:
  `feat:` → MINOR; `fix:`/`perf:`/`chore:`/`docs:`/`refactor:`/`test:`/`ci:`/`build:` → PATCH; `type!:` or a
  `BREAKING CHANGE:` footer → MAJOR, only for genuinely breaking changes (e.g. dropping a photobooth-app major,
  an incompatible state schema with a raised `MIN_READER_VERSION`, incompatible config).
- Workflows: pin third-party actions to commit SHAs, least-privilege permissions, credentials only in the
  `package-repository` environment, never exposed to pull requests.

## Development

- **Docker-based development is mandatory** (`docker compose run --rm test|unit|integration|lint|format|build|package-test|shell|lock`).
  Do not install Python or packages on the host. Docker is never used on the production Raspberry Pi.
- Tests: `tests/fakes.py` + `tests/mock_gallery.py` (unit), the real photobooth-app 9.2.2 (integration, entry-point
  discovery), `tools/package_lifecycle_test.py` (real pipx with the built wheel). Every adapter must pass
  `tests/adapter_contract.py`. Test failure paths (offline, auth, conflicts, crashes, restarts, incompatible versions).
- Conventions: relative imports inside the package; UUIDs as canonical lowercase strings (`core.util.normalize_uuid`);
  UTC ISO 8601 timestamps with `Z` from the engine's `Clock` (never `datetime.now()` in the store); line length 150,
  `ruff check` and `ruff format` must pass. Keep `tests/mock_gallery.py`, `core/api_client.py`,
  `docs/api-contract.md` and `docs/openapi.yaml` consistent.

## Documentation maintenance

- `README.md` is maintained documentation, not a one-time deliverable. Its top sections (About, Raspberry Pi
  installation and usage, Local development quick start, Publishing a release) hold the frequently needed commands.
  Whenever development commands, install/upgrade/rollback/uninstall commands, package names, release procedures or
  supported versions change, update the README **in the same change**.
- Detailed documentation belongs in `docs/` (architecture, decisions, API contract, compatibility, development,
  package repository setup, installation troubleshooting, recovery and rollback, migration from Rclone, Raspberry Pi
  testing, status). Link it from the README instead of duplicating it.
- Only document commands that were actually run; mark anything provisional or depending on unconfigured
  infrastructure as such.
- When behavior or rules change, also update `docs/status.md`, `docs/decisions.md`, `docs/compatibility.md`, the API
  contract docs, this file and `.github/agents/photoz-gallery-sync.agent.md`. Record new requirement documents as
  plan addenda in `docs/` while keeping the original plan.
