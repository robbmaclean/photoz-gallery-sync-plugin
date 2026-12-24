# Installation troubleshooting

Commands are the ones from the README; `FL` below stands for
`--isolated --no-index --find-links=https://packages.robbmaclean.com/python/simple/photoz-gallery-sync-plugin/`.

| Message / symptom | Meaning | What to do |
|---|---|---|
| `Can't inject 'photoz-gallery-sync-plugin' into nonexistent Virtual Environment 'photobooth-app'` | photobooth-app is not installed with pipx for this user (or `PIPX_HOME` differs). | Run the commands as the user that runs the `photobooth-app` service. `pipx list` must show it. |
| `ResolutionImpossible` / `conflicting dependencies` / `Cannot install … because these package versions have conflicting dependencies` | Your photobooth-app is not a 9.x release (the major version this plugin supports). Nothing was changed. | Keep the current setup, or wait for a plugin release that supports that major version. See [compatibility.md](compatibility.md). |
| `No matching distribution found for photoz-gallery-sync-plugin` | The package page is unreachable or has no matching version (or no release has been published yet). | Open the `--find-links` URL in a browser; check DNS/Internet; check the version number. |
| `requires a different Python` | The Python of photobooth-app's venv is older than 3.11. | Use Raspberry Pi OS Trixie (Python 3.13). |
| SSL / certificate errors | Wrong system time (no RTC, no NTP yet) or a captive portal. | Wait for time sync (`timedatectl`), connect to a normal network, retry. |
| `externally-managed-environment` | You used `pip install` instead of `pipx inject`. | Use the README commands; never `sudo pip`. |
| photobooth-app missing after uninstall | `pipx uninject` was run without `--leave-deps`. | `pipx install --force photobooth-app==<your previous version>`, restart. |
| Installed, but no "Photoz Gallery Sync" card after restart | photobooth-app not restarted, or the plugin failed to import. | `systemctl --user restart photobooth-app`; `journalctl --user -u photobooth-app -b \| grep -iE "photoz\|plugin"`. |
| photobooth-app does not start; log: `ModuleNotFoundError: No module named 'photoz_gallery_sync_plugin.photoz_gallery_sync_plugin'` | A copy exists in `~/photobooth-data/plugins/photoz_gallery_sync_plugin` (photobooth-app imports `./plugins/<name>` as `<name>.<name>`; the installed package no longer has that module). | Delete that directory and restart. |
| Card: `disabled: another copy of this plugin is registered` | An old directory install (e.g. `~/photobooth-data/plugins/photoz_gallery_sync`) is present. | Delete it and restart. |
| Card warning: `photobooth-app X has not been tested` | A 9.x release other than 9.2.2. | Works; retention stays off unless allowed under Advanced. |
| Log: `not supported; plugin disabled` / `hooks changed` | photobooth-app was changed to another major, or a 9.x release changed a hook. | Return to a working photobooth-app version or wait for a plugin release; the queue is kept. |
| Card: `failed to start: StateVersionError` | The state was written by a newer plugin release with an incompatible format (after a rollback). | Install that newer release again, or see [recovery-and-rollback.md](recovery-and-rollback.md). |

Useful checks:

```bash
pipx list --short
pipx runpip photobooth-app list | grep -iE "photobooth-app|photoz-gallery-sync-plugin"
pipx runpip photobooth-app check            # dependency consistency of the photobooth-app environment
journalctl --user -u photobooth-app -b | grep -i photoz
```
