# Recovery and rollback

## What is stored where

| Path (under `~/photobooth-data`) | Contents | Touched by pipx install/upgrade/uninstall? |
|---|---|---|
| photobooth-app's pipx venv (`~/.local/share/pipx/venvs/photobooth-app`) | the plugin code | yes — only the plugin package |
| `config/plugin_photoz_gallery_sync.json` (+ `_backup-*` copies by photobooth-app) | settings incl. device token | no |
| `photoz-gallery-sync/state.sqlite` | upload queue, archive ledger, share tokens, deletion records, sync cursor | no |
| `photoz-gallery-sync/snapshots/` | immutable copies of photos not yet archived | no |
| `photoz-gallery-sync/state.sqlite.schema<N>.bak` | automatic backup taken before a state upgrade | no |

Upgrades, rollbacks, `pipx reinstall photobooth-app` and uninstalling keep all of this (verified by the automated
package lifecycle test). Unarchived photos may exist **only** in `snapshots/` (e.g. after a bulk clear); never delete
that directory while uploads are pending.

## Rolling back to an earlier plugin version

```bash
pipx inject --force photobooth-app "photoz-gallery-sync-plugin==X.Y.Z" --pip-args="--isolated --no-index --find-links=https://packages.robbmaclean.com/python/simple/photoz-gallery-sync-plugin/"
systemctl --user restart photobooth-app
```

The state database records two numbers: the schema version it was written with and the oldest schema version that
can still read it. Additive changes keep older releases working, so rolling back is normally safe. If a newer
release made an incompatible change, the older release refuses to use the state (card: `failed to start:
StateVersionError …`) and changes nothing. Then either install the newer release again, or restore the backup that
was taken before the upgrade (this loses queue changes made since the upgrade):

```bash
systemctl --user stop photobooth-app
cd ~/photobooth-data/photoz-gallery-sync
mv state.sqlite state.sqlite.newer && rm -f state.sqlite-wal state.sqlite-shm
cp state.sqlite.schema<N>.bak state.sqlite
systemctl --user start photobooth-app
```

Such releases are marked as breaking (`!` / `BREAKING CHANGE`), so they bump the MAJOR version and the release notes say so.

## Recovering from common situations

- **Plugin misbehaves during an event:** turn **enabled** off in the Admin Center (or uninstall). Photos keep being
  taken; the queue waits. Turn it on later to catch up.
- **photobooth-app was removed by `pipx uninject` without `--leave-deps`:** `pipx install --force photobooth-app==<your version, e.g. 9.2.2>`
  and restart. Your photos, photobooth-app config and plugin state are in `~/photobooth-data` and are untouched.
- **Interrupted upgrade (power loss during pipx):** run the upgrade command again; if photobooth-app does not start,
  `pipx install --force photobooth-app==<your version>` (keeps the plugin), then run the upgrade command again. Avoid plain
  `pipx reinstall photobooth-app` if photobooth-app was originally installed without a version pin: it reinstalls the
  newest photobooth-app.
- **Corrupted state database:** stop photobooth-app, move `state.sqlite*` aside (keep it), start again. The plugin
  re-discovers all photos still on the Pi (current revisions) and uploads them; the gallery deduplicates. Share
  tokens in the old database are lost for QR codes not yet registered — keep the file for investigation.

## Removing all plugin data (only when retiring a booth)

1. Make sure nothing is pending: Admin Center card shows *pending uploads 0* and *deletions to send 0*, or
   `sqlite3 ~/photobooth-data/photoz-gallery-sync/state.sqlite "select count(*) from files where status not in ('archived','cancelled');"` prints `0`.
2. Uninstall with the README command and restart.
3. `rm -rf ~/photobooth-data/photoz-gallery-sync ~/photobooth-data/config/plugin_photoz_gallery_sync.json*`
4. Revoke the device token in the gallery.
