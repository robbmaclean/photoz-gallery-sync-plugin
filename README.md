# photoz-gallery-sync-plugin

[![Build and release](https://github.com/robbmaclean/photoz-gallery-sync-plugin/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/robbmaclean/photoz-gallery-sync-plugin/actions/workflows/ci.yml)

A [photobooth-app](https://photobooth-app.org/) plugin that archives every photo booth picture to the
[Photoz gallery](https://photoz.robbmaclean.com) and puts offline-capable share QR codes on the kiosk.

- **Supported photobooth-app:** any 9.x release (tested with 9.2.2). Other major versions are refused at install time.
- **Raspberry Pi:** Raspberry Pi OS 64-bit (Debian 13 Trixie), Python 3.13, photobooth-app installed with pipx.
- **Package repository:** `https://packages.robbmaclean.com/python/simple/`

## Contents

- [About](#about)
- [Raspberry Pi installation and usage](#raspberry-pi-installation-and-usage)
- [Local development quick start](#local-development-quick-start)
- [Publishing a release](#publishing-a-release)
  - [Testing a pre-release on the photo booth](#testing-a-pre-release-on-the-photo-booth-before-merging)
  - [One-time publishing setup](#one-time-publishing-setup)
- [Versioning](#versioning)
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
- A Photoz gallery with GallerySync (API v1) and admin access to it, to create the booth's device ID and credential
  ([configure](#configure-in-the-admin-center), step 1).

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
pipx inject --force photobooth-app "photoz-gallery-sync-plugin==1.0.0" --pip-args="--isolated --no-index --find-links=https://packages.robbmaclean.com/python/simple/photoz-gallery-sync-plugin/"
systemctl --user restart photobooth-app
```

Replace `1.0.0` with the version you want; all published versions are listed on the
[project index](https://packages.robbmaclean.com/python/simple/photoz-gallery-sync-plugin/) and the GitHub Releases page,
and stay available. Before rolling back, read [recovery and rollback](docs/recovery-and-rollback.md)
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

1. **Gallery** (`https://photoz.robbmaclean.com`, or `https://staging.photoz.robbmaclean.com` for testing): sign in as
   admin → **App settings → Photo booths → Add photo booth**. Copy the **device id** and **credential** it shows;
   the credential is shown **only once** (lost it? use **New credential** there).
2. **Booth:** photobooth-app Admin Center → configuration → **Photoz Gallery Sync** tab
   (exact menu label not yet checked on the Pi; the field help texts repeat where to find the device ID and token):
   - **Gallery base URL** = the gallery address from step 1 (no `/api/v1`)
   - **Device ID** = the device id
   - **Device API token** = the credential
   - **Enabled** on → save.
3. photobooth-app **Share** settings: turn **check link connection** off (otherwise QR codes are hidden while offline).
4. Admin Center dashboard → **Photoz Gallery Sync** card: status `running`, pending uploads go to 0.
5. Take a test photo and scan its QR code.
6. Before switching production: [Raspberry Pi checklist](docs/raspberry-pi-testing.md), then
   [switch from Rclone](docs/migration-from-rclone.md).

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
- **Do not copy the plugin into `~/photobooth-data/plugins/`.** The installed package is used. A copy named
  `photoz_gallery_sync_plugin` there stops photobooth-app from starting (it fails to import it); a copy under
  another name disables the plugin with a clear status.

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

The wheel is written to `dist/photoz_gallery_sync_plugin-0.0.0+local-py3-none-any.whl` on your computer (real versions
are assigned by CI, see [Versioning](#versioning)).
To update pinned dependencies, edit `requirements/dev.in`, run `docker compose run --rm lock`, then
`docker compose build`. A VS Code dev container definition (`.devcontainer/`) reuses the same image.
Details: [docs/development.md](docs/development.md).

## Publishing a release

**Every push to `main` is a release.** There is no manual version bump and no manual tag:

```bash
git switch -c my-change                   # work on a branch
git commit -m "feat: show upload progress on the dashboard card"   # Conventional Commits, see Versioning
git push -u origin my-change              # open a pull request; CI tests and builds it
# merge the pull request (or: git switch main && git merge my-change && git push origin main)
```

The [Build and release workflow](.github/workflows/ci.yml) then, for that commit on `main`:

1. calculates the version with GitVersion (e.g. `1.3.0`), runs lint, unit, integration and pipx lifecycle tests and
   builds the wheel once,
2. uploads that exact wheel to `https://packages.robbmaclean.com/python/releases/photoz-gallery-sync-plugin/`, updates
   `https://packages.robbmaclean.com/python/simple/photoz-gallery-sync-plugin/`, downloads it back, compares the hash,
   installs it with pipx and checks it reports the expected version,
3. tags the commit `v1.3.0` and creates the [GitHub Release](https://github.com/robbmaclean/photoz-gallery-sync-plugin/releases)
   `v1.3.0` with the wheel and `SHA256SUMS` (plus a build provenance attestation when the repository is public).

Pull requests are tested and built but never published.

Verify: the workflow run is green and its summary shows *Released and tagged `v1.3.0`*; the release page lists the
wheel; the [project index](https://packages.robbmaclean.com/python/simple/photoz-gallery-sync-plugin/) lists the version.
Optionally `gh attestation verify <wheel> --repo robbmaclean/photoz-gallery-sync-plugin`.

Published versions are never overwritten or deleted, so every earlier version stays installable for rollback.
**Publishing does not upgrade any photo booth**; run the upgrade command on each booth when convenient.

### Testing a pre-release on the photo booth before merging

1. On GitHub: *Actions → Build and release → Run workflow*, choose your branch, *Run workflow*.
2. When the run is green, its summary shows the published pre-release and the exact install command, e.g.

   ```bash
   pipx inject --force photobooth-app "photoz-gallery-sync-plugin==1.4.0.dev57+qr.codes" --pip-args="--isolated --no-index --find-links=https://packages.robbmaclean.com/python/simple/photoz-gallery-sync-plugin/"
   systemctl --user restart photobooth-app
   ```

   The dashboard card then shows *plugin version* `1.4.0.dev57+qr.codes (a1b2c3d)`.
3. After testing, merge the pull request. The `main` build releases the production version (e.g. `1.4.0`).
4. On the booth, run the normal [upgrade command](#upgrade). It moves from the pre-release to the production release
   when that is newer (`1.4.0` is newer than `1.4.0.dev57…`). If `main` released a lower version (for example the
   merge commit was a `fix:` while the branch had a `feat:`), use the [specific version command](#install-a-specific-version--roll-back)
   with the production version instead.

Pre-release versions:

| Branch | Package version | Example |
|---|---|---|
| `release/*`, `hotfix/*` | `X.Y.Zrc<run>` | `1.4.0rc57` |
| any other branch | `X.Y.Z.dev<run>+<branch>` | `1.4.0.dev57+qr.codes` (branch `feature/qr-codes`) |

`X.Y.Z` is the version GitVersion expects for the branch, `<run>` the workflow run number (every run is unique).
Pre-releases are published to the package index only — never tagged and never on GitHub Releases — and **are never
installed by the normal install or upgrade commands**: pip only picks a pre-release when you name its exact version.
A run of the same branch can be repeated at any time; each produces a new version.

### One-time publishing setup

Needed once so the workflow can upload to packages.robbmaclean.com. Without it, releases go to GitHub Releases only
(with a warning). `USER` = the DreamHost user that owns the subdomain. Details:
[docs/package-repository-setup.md](docs/package-repository-setup.md).

**DreamHost panel**

- [ ] *Users*: set `USER` to type **SSH** (FTP-only does not work).
- [ ] *Websites*: subdomain `packages.robbmaclean.com` owned by `USER`, **HTTPS** (Let's Encrypt) on.

**Your computer (macOS/Linux terminal)**

- [ ] Create the key, install its public half on the host (asks for `USER`'s password once), record the host key:

  ```bash
  ssh-keygen -t ed25519 -N "" -f photoz-publish-key
  ssh USER@packages.robbmaclean.com "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys" < photoz-publish-key.pub
  ssh-keyscan -t ed25519 packages.robbmaclean.com > photoz-known-hosts
  ```

**GitHub** (*Settings → Environments → New environment* `package-repository`, no branch restriction)

- [ ] Secret `PACKAGES_SSH_PRIVATE_KEY` = contents of `photoz-publish-key` (no `.pub`; macOS: `pbcopy < photoz-publish-key`)
- [ ] Secret `PACKAGES_SSH_KNOWN_HOSTS` = contents of `photoz-known-hosts` (`pbcopy < photoz-known-hosts`)
- [ ] Variable `PACKAGES_SSH_HOST` = `packages.robbmaclean.com`
- [ ] Variable `PACKAGES_SSH_USER` = `USER`
- [ ] Variable `PACKAGES_PYTHON_ROOT` = `/home/USER/packages.robbmaclean.com/python`
- [ ] Variable `PACKAGES_BASE_URL` = `https://packages.robbmaclean.com/python`

**Finish**

- [ ] Delete the local files: `rm photoz-publish-key photoz-publish-key.pub photoz-known-hosts`
- [ ] Re-run the workflow on `main` (*Actions → Build and release → Run workflow*).

## Versioning

- **No version number is ever committed.** The version is calculated in GitHub Actions by
  [GitVersion 7](https://gitversion.net/) ([GitVersion.yml](GitVersion.yml)) from the latest `vX.Y.Z` tag and the
  [Conventional Commits](https://www.conventionalcommits.org/) messages since then. `main` builds get `X.Y.Z`, other
  branches the SemVer pre-release `X.Y.Z-branch.N`, which becomes a Python pre-release version
  ([see above](#testing-a-pre-release-on-the-photo-booth-before-merging)). The first release is `1.0.0`.
- **Commit messages decide the next version**, so choose the type deliberately:

  | Commit message | Next version |
  |---|---|
  | `feat: …` (user-visible feature) | MINOR (1.2.3 → 1.3.0) |
  | `fix:`, `perf:`, `chore:`, `docs:`, `refactor:`, `test:`, `ci:`, `build:` … | PATCH (1.2.3 → 1.2.4) |
  | `feat!: …`, `fix!: …` (any type with `!`) or a `BREAKING CHANGE:` footer | MAJOR (1.2.3 → 2.0.0) — only for genuinely breaking changes, e.g. dropping a photobooth-app major version or an incompatible state change |

  All commits since the last release count; the highest bump wins. `+semver: minor` / `+semver: major` in a message
  also work. `main` always moves at least one PATCH.
- **Where it appears:** the wheel version and file name (`1.3.0`, pre-releases `1.3.1rc57` / `1.3.1.dev57+branch`),
  the package index, the GitHub Release (releases only), the plugin's Admin Center dashboard card
  (*plugin version* `1.3.0 (a1b2c3d)`), and the `plugin_version` sent to the gallery. CI passes `APP_VERSION`
  (`<semVer> (<sha>)`), `APP_BRANCH` and `APP_BUILD_NUMBER` to the build; `hatch_build.py` writes the result only into
  the built wheel.
- **Tags** `vX.Y.Z` are created automatically after a successful release from `main`; they are the base for the next
  calculation. Do not create or move them by hand.
- Local builds (`docker compose run --rm build`) without `APP_VERSION` produce `0.0.0+local` (display `local`);
  source/editable installs report `dev`. To try a specific version locally: `APP_VERSION="1.2.3 (test)" docker compose run --rm build`
  (PowerShell: `$env:APP_VERSION="1.2.3 (test)"; docker compose run --rm build`); for a pre-release also set
  `APP_BRANCH` and `APP_BUILD_NUMBER`, e.g. `APP_VERSION="1.4.0-qr-codes.1 (test)" APP_BRANCH=feature/qr-codes APP_BUILD_NUMBER=57`.
- Check what CI would calculate for the current checkout:
  `docker run --rm -e DO_NOT_TRACK=1 -v "${PWD}:/repo" gittools/gitversion:7.0.2 /repo --output json --show-variable SemVer`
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
| Plugin version | SemVer from Git, see [Versioning](#versioning) | GitVersion in CI (never in the repository) |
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
gallery. Publishing to the package repository works ([status](docs/status.md)).

## License

No license has been chosen yet; all rights reserved by the author.
