# photoz-gallery-sync-plugin

[![CI](https://github.com/robbmaclean/photoz-gallery-sync-plugin/actions/workflows/ci.yml/badge.svg)](https://github.com/robbmaclean/photoz-gallery-sync-plugin/actions/workflows/ci.yml)
[![Release](https://github.com/robbmaclean/photoz-gallery-sync-plugin/actions/workflows/release.yml/badge.svg)](https://github.com/robbmaclean/photoz-gallery-sync-plugin/actions/workflows/release.yml)

A [photobooth-app](https://photobooth-app.org/) plugin that archives every photo booth picture to the
[Photoz gallery](https://photoz.robbmaclean.com) and puts offline-capable share QR codes on the kiosk.

- **Supported photobooth-app:** any 9.x release (tested with 9.2.2). Other major versions are refused at install time.
- **Raspberry Pi:** Raspberry Pi OS 64-bit (Debian 13 Trixie), Python 3.13, photobooth-app installed with pipx.
- **Package repository:** `https://packages.robbmaclean.com/python/simple/` *(provisional, see [status](#project-status))*

## Contents

- [About](#about)
- [Raspberry Pi installation and usage](#raspberry-pi-installation-and-usage)
- [Local development quick start](#local-development-quick-start)
- [Publishing a release](#publishing-a-release)
- [Configuration](#configuration)
- [Features](#features)
- [Supported versions and compatibility policy](#supported-versions-and-compatibility-policy)
- [Architecture](#architecture)
- [Testing strategy](#testing-strategy)
- [Troubleshooting](#troubleshooting)
- [Documentation](#documentation)
- [Project status](#project-status)
- [License](#license)

## About

The photo booth should behave like an appliance: plug it in, take pictures, let it sync, shut it down.
This plugin replaces photobooth-app's built-in Rclone synchronizer for the Photoz gallery:

- It runs **inside photobooth-app** as a normal Python plugin, installed into photobooth-app's own pipx
  environment and discovered through photobooth-app's native plugin entry point.
- It uploads media to the gallery over **authenticated HTTPS** (`https://photoz.robbmaclean.com/api/v1`, see the
  [API contract](docs/api-contract.md)) from a background worker with a durable local queue.
- The booth works **completely offline**: capturing, editing, QR codes and deleting never need the network.
  Everything catches up automatically when connectivity returns, even weeks later.
- Primary features: every photo, collage, animation and video with all filter revisions and camera originals;
  collage relationships; stable offline QR share links (`/share/<token>`); two-way intentional deletion;
  optional automatic local cleanup after verified archival. See [Features](#features).

## Raspberry Pi installation and usage

Everything below runs on the Raspberry Pi as the user that runs photobooth-app (no `sudo`, no Docker, no compiler).

### Prerequisites

- Raspberry Pi OS 64-bit (Debian 13 Trixie) with its Python 3.13 and `pipx` (`sudo apt install pipx` if missing).
- photobooth-app **9.x** installed with pipx and running as the systemd user service `photobooth-app`, working
  directory `~/photobooth-data`. Check: `pipx list --short` must show `photobooth-app 9.<something>`.
- Internet access to `packages.robbmaclean.com` **only while installing or upgrading**.
- A device ID and device API token issued by the Photoz gallery, and a gallery that implements
  [API v1](docs/api-contract.md) including the parts marked *plugin addition*.

### Install

```bash
pipx inject photobooth-app photoz-gallery-sync-plugin --pip-args="--isolated --no-index --find-links=https://packages.robbmaclean.com/python/simple/photoz-gallery-sync-plugin/"
systemctl --user restart photobooth-app
```

Then configure it (below). Installing does not enable the plugin and does not disable Rclone.

### Upgrade

```bash
pipx inject --force photobooth-app photoz-gallery-sync-plugin --pip-args="--isolated --no-index --find-links=https://packages.robbmaclean.com/python/simple/photoz-gallery-sync-plugin/ --upgrade"
systemctl --user restart photobooth-app
```

### Install a specific version / roll back

```bash
pipx inject --force photobooth-app "photoz-gallery-sync-plugin==0.1.0" --pip-args="--isolated --no-index --find-links=https://packages.robbmaclean.com/python/simple/photoz-gallery-sync-plugin/"
systemctl --user restart photobooth-app
```

All published versions stay available. Before rolling back, read [recovery and rollback](docs/recovery-and-rollback.md)
(a release with a newer state format may need a newer plugin; the plugin then shows that on its dashboard card).

### Uninstall

```bash
pipx uninject --leave-deps photobooth-app photoz-gallery-sync-plugin
systemctl --user restart photobooth-app
```

> **Always include `--leave-deps`.** Without it, pipx also uninstalls photobooth-app itself (it is the plugin's
> declared dependency). If that happened, run `pipx install --force photobooth-app==<your version, e.g. 9.2.2>` and restart.

### Check what is installed

```bash
pipx runpip photobooth-app list | grep -iE "photobooth-app|photoz-gallery-sync-plugin"
```

### Restarting

`systemctl --user restart photobooth-app` — do it at a maintenance moment, never during an event or capture.
Nothing restarts or upgrades automatically.

### Configure in the Admin Center

1. Open the photobooth-app Admin Center → configuration → plugins → **Photoz Gallery Sync**
   (the exact menu label has not been checked on the Pi yet).
2. Enter the device ID and device API token from the gallery, keep the gallery URL, turn **enabled** on, save.
3. In photobooth-app's **Share** settings, turn **check link connection** off (otherwise photobooth-app hides
   QR codes while the gallery is unreachable; the plugin's dashboard card warns while it is on).
4. Check the **Photoz Gallery Sync** card on the Admin Center dashboard: status `running`, pending uploads drain.
5. Validate with the [Raspberry Pi checklist](docs/raspberry-pi-testing.md), then
   [switch from Rclone](docs/migration-from-rclone.md) deliberately.

### Things you need to know

- **Why the long install command?** Raspberry Pi OS ships `/etc/pip.conf` with an extra package index (piwheels).
  With a plain `--index-url`, pip could pull a different photobooth-app from that index and silently replace
  your installation (we reproduced this). `--isolated --no-index --find-links=…` restricts pip to the plugin's
  own page, so photobooth-app and its dependencies can never be changed by these commands.
- **Which photobooth-app versions work:** any 9.x release installs and runs (checked with 9.0.0, 9.1.0, 9.2.0,
  9.2.1 and 9.2.2). On 9.x releases other than the tested 9.2.2 the dashboard card shows a warning and automatic
  local cleanup (retention) stays off unless you allow it under *Advanced*; uploads, QR codes and deletion sync work.
- **Incompatible photobooth-app:** if photobooth-app is not 9.x (e.g. 8.x or a future 10.x), the install/upgrade fails
  with `ResolutionImpossible … conflicting dependencies` and nothing is changed. Stay on the plugin version you have,
  or wait for a plugin release that supports that major version ([compatibility](docs/compatibility.md)).
- **Upgrading photobooth-app separately** (e.g. `pipx upgrade photobooth-app`) within 9.x keeps the plugin working.
  An upgrade to another major version does not break the booth either: the plugin disables itself, keeps its queue
  and logs the reason. Do not use `pipx upgrade --include-injected`; it may upgrade photobooth-app too.
- **Persistent data** lives outside the package and survives upgrades, rollbacks, `pipx reinstall` and uninstall:
  `~/photobooth-data/photoz-gallery-sync/` (queue, snapshots, share tokens, deletion records) and
  `~/photobooth-data/config/plugin_photoz_gallery_sync.json` (settings incl. the device token, mode 0600).
  Delete them only as described in [recovery and rollback](docs/recovery-and-rollback.md).
- **Offline:** the package repository is only needed to install or upgrade. Photo taking, QR codes and deletion
  always work offline; uploads resume automatically.
- **Known limitations:** two filter edits applied within the same instant can lose the intermediate revision
  (recorded as a "revision gap", never mislabeled), and a crash in the middle of photobooth-app's own delete can
  lose that deletion intent (the photo is then still archived; delete it in the gallery). Details in
  [compatibility](docs/compatibility.md#known-limitations-cannot-be-fully-solved-from-a-plugin-without-patching-upstream).
- **Do not copy the plugin into `~/photobooth-data/plugins/`.** The installed package is used; a copy there is
  ignored with an error in the log.

More help: [installation troubleshooting](docs/installation-troubleshooting.md) ·
[recovery and rollback](docs/recovery-and-rollback.md) · [migration from Rclone](docs/migration-from-rclone.md).

## Local development quick start

Only **Git**, an editor and **Docker with Docker Compose** are needed (Windows, macOS or Linux; Python is not
installed on your computer). The dev image mirrors the Pi: Debian Trixie, Python 3.13, pipx and the real
photobooth-app 9.2.2. Run the commands from the repository root (PowerShell, Terminal, bash — they are identical).

```bash
git clone https://github.com/robbmaclean/photoz-gallery-sync-plugin.git
cd photoz-gallery-sync-plugin
docker compose build                      # build the dev image (first time / after requirements change)
docker compose run --rm test              # all automated tests: unit + integration with photobooth-app 9.2.2
docker compose run --rm unit              # unit tests only (fast)
docker compose run --rm integration       # integration tests against the real photobooth-app 9.2.2
docker compose run --rm lint              # ruff lint + format check
docker compose run --rm format            # apply ruff fixes and formatting
docker compose run --rm build             # build the wheel + check metadata
docker compose run --rm package-test      # install the built wheel with pipx: install/upgrade/rollback/uninstall
docker compose run --rm shell             # interactive shell in the dev environment
```

The wheel is written to `dist/photoz_gallery_sync_plugin-<version>-py3-none-any.whl` on your computer.
To update pinned dependencies, edit `requirements/dev.in`, run `docker compose run --rm lock`, then
`docker compose build`. A VS Code dev container definition (`.devcontainer/`) reuses the same image.
Details: [docs/development.md](docs/development.md).

## Publishing a release

Versions follow [Semantic Versioning](https://semver.org/) and live in one place:
`__version__` in [photoz_gallery_sync_plugin/__init__.py](photoz_gallery_sync_plugin/__init__.py).
A release is published **only** when a tag `vMAJOR.MINOR.PATCH` matching that version is pushed.

```bash
# 1. bump the version, update docs/status.md (and README if commands or supported versions changed)
git commit -am "Release 0.2.0"
git push origin main                      # wait for the CI workflow to pass
# 2. tag and push: this starts the Release workflow
git tag v0.2.0
git push origin v0.2.0
```

(GitHub UI alternative, not yet tested: *Releases → Draft a new release → Choose a tag → type `v0.2.0` → target `main` →
Publish*. The workflow then attaches the wheel to that release.)

The [Release workflow](.github/workflows/release.yml) validates the tag, runs all checks, builds the wheel, runs the
pipx lifecycle test on that exact wheel, then:

1. attaches the wheel and `SHA256SUMS` to the [GitHub Release](https://github.com/robbmaclean/photoz-gallery-sync-plugin/releases)
   (plus a build provenance attestation when the repository is public),
2. uploads the same wheel to `https://packages.robbmaclean.com/python/releases/photoz-gallery-sync-plugin/` and
   updates `https://packages.robbmaclean.com/python/simple/photoz-gallery-sync-plugin/`,
3. downloads it back, compares the hash and installs it with pipx.

Verify: the workflow run is green; the release page lists the wheel; the
[project index](https://packages.robbmaclean.com/python/simple/photoz-gallery-sync-plugin/) lists the new version.
Optionally `gh attestation verify <wheel> --repo robbmaclean/photoz-gallery-sync-plugin`.

Published versions are never overwritten or deleted, so every earlier version stays installable for rollback.
**Publishing does not upgrade any photo booth**; run the upgrade command on each booth when convenient.

> **Provisional:** publishing to packages.robbmaclean.com needs the one-time DreamHost and GitHub setup in
> [docs/package-repository-setup.md](docs/package-repository-setup.md). Until it is configured the workflow
> publishes to GitHub Releases only and warns. The SSH publishing step has not yet run against DreamHost.

## Configuration

| Setting | Default | Notes |
|---|---|---|
| Connection → enabled | off | Turn on after entering credentials. |
| Connection → gallery base URL | `https://photoz.robbmaclean.com` | HTTPS required (plain HTTP only for `localhost` testing). |
| Connection → device ID / device API token | empty | Issued by the gallery. Never logged or put into QR codes. |
| Connection → sync interval | 60 s | Periodic reconciliation and deletion sync. New photos upload immediately. |
| Retention → enabled / dry run | off / on | Enable dry run first, check the log, then disable dry run. Only on tested photobooth-app versions unless allowed below. |
| Retention → grace period | 24 h | Measured only with a synchronized clock. |
| Retention → minimum free space | 5 GiB / 15 % | The larger value applies. Below it, archived media is removed early. |
| Advanced → allow retention on untested photobooth-app version | off | Lets retention delete local media on a 9.x release other than 9.2.2. |

## Features

- Uploads processed media, every committed filter revision (immutable snapshots) and camera originals once.
- Collage/animation/multicamera relationships via `job_identifier` and `component_index`; hidden components included.
- Durable SQLite queue that survives crashes, power loss and months unplugged; versioned state migrations.
- Visible photos first, retries with exponential backoff + jitter, idempotent uploads, verified acknowledgments.
- Offline share tokens (256-bit) stable across edits and restarts; only their hash is sent; revocations are final.
- Two-way intentional deletion with tombstones; collage deletion removes the whole capture job; bulk clear stays local.
- Capture-time trust tracking for Pis that boot without network time.
- Optional automatic local retention (grace period, disk pressure, dry run), disabled by default.

## Supported versions and compatibility policy

| Concept | Current value | Where it is defined |
|---|---|---|
| Plugin version | 0.1.0 (SemVer) | `photoz_gallery_sync_plugin/__init__.py` |
| Allowed photobooth-app versions | any 9.x | wheel dependency `photobooth-app>=9,<10`, kept in sync with `SUPPORTED_MAJORS` by a test |
| Tested photobooth-app versions | 9.2.2 | `VERIFIED_VERSIONS` (other 9.x: warning, retention off by default) |
| Gallery integration API | v1 | [docs/api-contract.md](docs/api-contract.md) |
| Python | ≥ 3.11 (3.13 tested) | `requires-python` |

Supporting a new photobooth-app **major** version needs a new adapter and a plugin release. A new 9.x release works
without a plugin release; it is added to `VERIFIED_VERSIONS` after the tests and the Raspberry Pi checklist pass on it. Details: [docs/compatibility.md](docs/compatibility.md).

## Architecture

Version-independent core (`photoz_gallery_sync_plugin/core/`: queue, snapshots, HTTP client, tokens, deletion,
retention) behind a `PhotoboothAdapter` interface; everything photobooth-app-version-specific lives in
`photoz_gallery_sync_plugin/adapters/` (v9 adapter, hooks, Admin Center config). Hooks only do local work; one
background thread does all networking. See [docs/architecture.md](docs/architecture.md) and [docs/decisions.md](docs/decisions.md).

## Testing strategy

- **Automated, hardware-independent** (Docker, CI): unit tests with simulated capture events and a mock gallery
  server; integration tests against the real photobooth-app 9.2.2 (native discovery, hooks, database); a pipx
  lifecycle test of the built wheel (install, discovery, upgrade, rollback, uninstall, incompatible versions);
  amd64 in every CI run, arm64 (emulated) on `main`.
- **Physical Raspberry Pi** (manual): camera, touchscreen UI, GPIO, real Wi-Fi outages, power loss, NTP and the
  real gallery — [docs/raspberry-pi-testing.md](docs/raspberry-pi-testing.md).

## Troubleshooting

| Symptom | What to do |
|---|---|
| Install says `Can't inject … into nonexistent Virtual Environment` | photobooth-app is not installed with pipx for this user. |
| Install says `ResolutionImpossible` / `conflicting dependencies` | photobooth-app is not 9.x. See *Incompatible photobooth-app* above. |
| No "Photoz Gallery Sync" card / config | Restart photobooth-app; check `journalctl --user -u photobooth-app \| grep -i photoz`. |
| Card says `disabled: …` | The reason is in the status (not enabled, credentials missing, unsupported major version, incompatible internals, duplicate copy). |
| `paused: authentication failed` | Wrong device ID/token or device disabled in the gallery. Fix and save. |
| `paused: gallery unreachable` | No network. Nothing to do; it retries automatically. |
| No QR code while offline | Turn off Share → *check link connection*. |

More: [docs/installation-troubleshooting.md](docs/installation-troubleshooting.md).

## Documentation

| Document | Contents |
|---|---|
| [original-development-plan.md](docs/original-development-plan.md) | Original requirements |
| [development-plan-addendum-1-packaging.md](docs/development-plan-addendum-1-packaging.md) | Packaging, Docker development, distribution and documentation requirements |
| [architecture.md](docs/architecture.md) · [decisions.md](docs/decisions.md) | Design and decision log |
| [api-contract.md](docs/api-contract.md) · [openapi.yaml](docs/openapi.yaml) | Shared gallery REST API v1 |
| [compatibility.md](docs/compatibility.md) | Supported versions, verified upstream behavior, known limitations |
| [development.md](docs/development.md) | Docker environment, test layout, CI details |
| [package-repository-setup.md](docs/package-repository-setup.md) | One-time DreamHost + GitHub Actions publishing setup |
| [installation-troubleshooting.md](docs/installation-troubleshooting.md) | Install/upgrade problems |
| [recovery-and-rollback.md](docs/recovery-and-rollback.md) | Rollback, state recovery, removing data |
| [migration-from-rclone.md](docs/migration-from-rclone.md) | Switching from the Rclone synchronizer |
| [raspberry-pi-testing.md](docs/raspberry-pi-testing.md) | Hardware integration checklist |
| [status.md](docs/status.md) | Implementation status and remaining work |

## Project status

Implemented and covered by automated tests; not yet validated on the physical Raspberry Pi or against the real
gallery. The GitHub repository, the DreamHost package repository and the release publishing have not been set up
yet, so no release has been published and the install commands above cannot work until the first release
([status](docs/status.md)).

## License

No license has been chosen yet; all rights reserved by the author.
