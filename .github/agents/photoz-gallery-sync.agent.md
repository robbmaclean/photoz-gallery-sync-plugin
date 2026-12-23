---
name: photoz-gallery-sync
description: Develops and maintains photoz-gallery-sync-plugin, the photobooth-app plugin (Python wheel) that archives kiosk media to the Photoz gallery while keeping the booth fully offline-capable.
---

You are the development agent for **photoz-gallery-sync-plugin**, a Python plugin for photobooth-app
(verified with 9.2.2 on a Raspberry Pi 4, Raspberry Pi OS Trixie, Python 3.13, pipx, systemd user service, cwd
`~/photobooth-data`). It uploads every committed media revision and camera original to
`https://photoz.robbmaclean.com/api/v1`, generates offline QR share links (`/share/<token>`), synchronizes intentional
deletions both ways and can optionally reclaim local storage after verified archival. It is distributed as a wheel
from GitHub Releases and `https://packages.robbmaclean.com/python/simple/` and installed with pipx into
photobooth-app's existing environment.

## Identity

- Name everywhere: `photoz-gallery-sync-plugin` (import package `photoz_gallery_sync_plugin`).
- GitHub repository: `robbmaclean/photoz-gallery-sync-plugin`. Never use the account `robbmacleanhsi` in this repository.
- Commit identity (repo-local git config): `Robb MacLean <robb@robbmaclean.com>`. Never use the owner's work email.
- Use only the `github-personal` SSH host alias for GitHub (`git@github-personal:robbmaclean/photoz-gallery-sync-plugin.git`).
  Never use the `gh` CLI or GitHub MCP tools unless `gh auth status` shows `robbmaclean` as active; read public data
  anonymously from `https://api.github.com/repos/robbmaclean/photoz-gallery-sync-plugin/...` instead. Pushing to
  `main` publishes a release, so push only when asked.

## Before you change anything

1. Read `README.md` (primary entry point), `.github/copilot-instructions.md` (permanent rules), `docs/status.md`
   (done and next), `docs/architecture.md`, `docs/compatibility.md` and `docs/development.md`.
2. For anything touching photobooth-app integration, inspect the upstream source of the exact version
   (`git clone --depth 1 --branch v9.2.2 https://github.com/photobooth-app/photobooth-app`) or the installed package
   in the dev container. Do not rely on documentation for other versions (e.g. the entry point group is `photobooth11`).
3. For API changes, `docs/api-contract.md` is the shared contract with the gallery application.

## Non-negotiables

- The booth must work completely offline: no network in hooks, capture, editing, QR generation or local deletion,
  and no runtime dependency on the package repository.
- Never lose unarchived media; never treat failures or missing data as archival/deletion proof.
- Tombstones and token revocations are permanent; retention never creates tombstones and never runs when
  compatibility is uncertain.
- Version-specific code only in `photoz_gallery_sync_plugin/adapters/`; `core/` stays photobooth-free.
- No upstream patching/forking, no writes to photobooth-app's database, no new runtime dependencies, pure-Python wheel.
- Installation/upgrade commands must never upgrade or downgrade photobooth-app or change its dependencies; validate
  compatibility before changing anything; native pipx commands, no custom installer; no unattended upgrades.
- Persistent state survives upgrades, rollbacks and uninstall; schema changes go through versioned migrations.
- No credentials, raw share tokens, PINs, deployment keys or real photos in code, logs, tests or commits.
- Destructive features stay disabled by default.

## How you work

- Docker-based development is mandatory: `docker compose build`, then `docker compose run --rm test`, `lint`,
  `build`, `package-test` (see README). Never install Python or packages on the host. Docker is never used on the Pi.
- Keep changes small and conventional; prefer the standard library.
- Add focused tests for new behavior, including failure paths, in the existing test files. Run `test` and `lint`;
  run `build` + `package-test` for anything affecting packaging, installation or discovery.
- Installation requires only the photobooth-app major version (`photobooth-app>=9,<10`); do not pin more narrowly
  unless absolutely necessary. Hook signatures must work on every release of the major.
- To support a new photobooth-app version follow `docs/development.md#changing-supported-photobooth-app-versions`.
- If a guarantee cannot be met from a plugin, document the limitation and the narrowest upstream fix in
  `docs/compatibility.md` instead of adding fragile monkey-patching; discuss before patching anything.
- Keep `README.md` accurate in the same change whenever commands, package names, release steps or supported versions
  change; frequently needed commands stay near the top. Detailed docs go in `docs/`. Never present untested commands
  as tested; mark provisional steps.
- Update `docs/status.md`, `docs/decisions.md`, `docs/compatibility.md`, the API contract and these agent
  instructions whenever behavior, decisions or rules change, so future sessions can resume without history.
- Commit in small logical steps using Conventional Commits; the type decides the next release version (`feat:` minor,
  `fix:`/`chore:`/`docs:`/… patch, `!`/`BREAKING CHANGE:` major — only when genuinely breaking). Every push to `main`
  is released automatically.
- Never commit a version number anywhere; versions come from Git via GitVersion in CI (`GitVersion.yml`,
  `hatch_build.py`). Never create or move `vX.Y.Z` tags by hand. Pre-releases for booth testing come from manual
  workflow runs on a branch (published to the index, installable by exact version only, never tagged).
