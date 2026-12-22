# photoz-gallery-sync-plugin

A [photobooth-app](https://photobooth-app.org/) plugin that archives every photo, collage, animation and
video — including every filter revision and the camera originals — to the Photoz gallery
(`https://photoz.robbmaclean.com`) over an authenticated HTTPS API, and puts offline-capable
`https://photoz.robbmaclean.com/share/<token>` QR codes on the kiosk.

It replaces photobooth-app's Rclone synchronizer for the gallery and is designed for an appliance-style
kiosk: plug in, take photos, let it sync, shut down. The booth never needs the network to capture, edit,
show QR codes or delete; synchronization catches up automatically when connectivity returns.

- Verified with **photobooth-app 9.2.2** (Raspberry Pi OS Trixie, Python 3.13, pipx install)
- No extra dependencies: uses Python's standard library plus packages photobooth-app already ships
- Destructive features (automatic local retention) are **off by default**

## Features

- Uploads processed media, every committed filter revision (immutable snapshots) and camera originals once
- Collage/animation/multicamera relationships via `job_identifier` and `component_index`; hidden components included
- Durable SQLite queue that survives crashes, power loss and months of being unplugged
- Priority for visible photos, retries with exponential backoff + jitter, idempotent uploads
- Offline share tokens (256-bit) that stay stable across edits and restarts; only their hash is sent
- Two-way intentional deletion with tombstones (kiosk ↔ gallery); bulk clear stays local-only
- Capture-time trust tracking for Pis that boot without NTP
- Optional automatic local retention with grace period, disk-pressure handling and dry-run mode
- Version-isolated integration (adapter per photobooth-app major version) that fails safe on unknown versions

## Installation (Raspberry Pi)

```bash
git clone <this repo> ~/photoz-gallery-sync-plugin
cd ~/photoz-gallery-sync-plugin
scripts/install.sh                     # copies photoz_gallery_sync/ to ~/photobooth-data/plugins/
systemctl --user restart photobooth-app
```

The plugin appears in the Admin Center plugin configuration as **Photoz Gallery Sync**. It is disabled
until you enable it. Installing it does **not** disable the Rclone synchronizer (see
[switching from Rclone](docs/raspberry-pi-testing.md#switching-from-rclone)).

Update: `git pull && scripts/install.sh && systemctl --user restart photobooth-app` (the previous copy is
kept in `~/photobooth-data/photoz-gallery-sync/plugin-backups/`; delete old backups when satisfied).

Uninstall / rollback: `scripts/uninstall.sh` (keeps queue and tokens) or `scripts/uninstall.sh --purge`
(refuses while files are still waiting to be archived), then restart photobooth-app and re-enable Rclone if needed.

## Configuration (Admin Center)

| Setting | Default | Notes |
|---|---|---|
| Connection → enabled | off | Turn on after entering credentials. |
| Connection → gallery base URL | `https://photoz.robbmaclean.com` | HTTPS required (plain HTTP only for `localhost` testing). |
| Connection → device ID / device API token | empty | Issued by the gallery. The token is stored in `config/plugin_photoz_gallery_sync.json` (mode 0600) and is never logged or put into QR codes. |
| Connection → sync interval | 60 s | Periodic reconciliation and deletion sync. New photos upload immediately. |
| Retention → enabled / dry run | off / on | Enable dry run first, check the log, then disable dry run. |
| Retention → grace period | 24 h | Measured only with a synchronized clock. |
| Retention → minimum free space | 5 GiB / 15 % | The larger value applies. Below it, archived media is removed early. |
| Advanced → allow unverified photobooth-app version | off | Only for 9.x releases not yet listed as verified. |

Also set **Share → check link connection = off** in photobooth-app, otherwise photobooth-app hides QR codes
while the gallery is unreachable. The plugin shows a warning on its dashboard card while it is on.

## Development

```bash
uv venv .venv --python 3.13
uv pip install --python .venv pytest requests ruff
.venv/bin/python -m pytest          # fast suite with fakes + mock gallery (real-app tests are skipped)
.venv/bin/ruff check . && .venv/bin/ruff format --check --line-length 150 photoz_gallery_sync tests
```

Integration tests against the real photobooth-app (plugin discovery, real hooks, DB and services):

```bash
uv venv .venv-pb --python 3.13
uv pip install --python .venv-pb "photobooth-app==9.2.2" pytest
.venv-pb/bin/python -m pytest      # runs everything including tests/test_photobooth_v9_integration.py
```

(On Windows use `.venv\Scripts\python`.) The mock gallery in `tests/mock_gallery.py` implements the
[API contract](docs/api-contract.md) and can be used as a reference for the gallery implementation.

## Documentation

- [docs/architecture.md](docs/architecture.md) — components, data flow, durable state, failure handling
- [docs/api-contract.md](docs/api-contract.md) / [docs/openapi.yaml](docs/openapi.yaml) — shared gallery API v1
- [docs/compatibility.md](docs/compatibility.md) — supported versions, verified upstream behavior, known limitations
- [docs/decisions.md](docs/decisions.md) — design decisions
- [docs/status.md](docs/status.md) — implementation status and remaining work
- [docs/raspberry-pi-testing.md](docs/raspberry-pi-testing.md) — on-device test checklist and Rclone switch-over
- [docs/original-development-plan.md](docs/original-development-plan.md) — the original requirements

## Troubleshooting

| Symptom | Check |
|---|---|
| Plugin card missing in dashboard | Plugin disabled, or not installed at `~/photobooth-data/plugins/photoz_gallery_sync/photoz_gallery_sync.py`. Check `journalctl --user -u photobooth-app`. |
| Status "disabled: photobooth-app X is unverified/unsupported" | Version check; see [compatibility.md](docs/compatibility.md). |
| Status "disabled: incompatible photobooth-app internals" | An integration point changed upstream; do not force-enable. |
| "paused: authentication failed" | Wrong device ID/token or device disabled in the gallery. Fix and save; sync resumes. |
| "paused: gallery unreachable" | No network/DNS/TLS. Nothing to do; it retries automatically. |
| No QR code shown offline | Disable Share → check link connection. |
| Conflicts / rejected / lost counts > 0 | See `last_error` in the `files` table of `~/photobooth-data/photoz-gallery-sync/state.sqlite`. Snapshots are kept for investigation. |
| Revision gaps > 0 | See `revision_gaps` table and [known limitations](docs/compatibility.md#known-limitations-cannot-be-fully-solved-from-a-plugin-without-patching-upstream). |
| Storage alert | Free space is below the threshold and nothing archived can be removed: get the booth online. |

Never commit device credentials, share tokens, event PINs or event photos to this repository.
