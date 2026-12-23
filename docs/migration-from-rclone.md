# Migration from the Rclone synchronizer

Installing photoz-gallery-sync-plugin does not disable photobooth-app's built-in Rclone synchronizer. Switch
deliberately, after validating the plugin against a **staging** gallery
([raspberry-pi-testing.md](raspberry-pi-testing.md)), so that two systems never write to — or delete from — the
production archive at the same time.

## Steps

1. Install the plugin with the README install command and restart photobooth-app.
2. Configure it with the staging gallery URL, a staging device ID and token. Make sure the Rclone remotes do not
   point at the gallery's storage while you test.
3. Run the Raspberry Pi checklist.
4. Switch the plugin to the production gallery URL, production device ID and token.
5. In the Rclone **Synchronizer** plugin configuration, for every remote that targets the gallery, disable
   **immediate sync**, **regular sync** and **share links** (or disable the synchronizer plugin entirely). This also
   avoids a second QR code.
6. In photobooth-app's **Share** settings, turn **check link connection** off.
7. `systemctl --user restart photobooth-app` at a quiet moment.
8. Take a test photo and confirm it appears in the production gallery and its QR code opens it.

## Existing photos

Photos already on the Pi are uploaded automatically by the plugin's startup reconciliation (only their current
revision; earlier filter revisions were overwritten before the plugin was installed). Photos that Rclone already
copied to some other storage are not imported by the plugin.

## Rolling back to Rclone

1. Turn **enabled** off in the plugin configuration (or uninstall it with the README uninstall command).
2. Re-enable the Rclone synchronizer settings you disabled.
3. Restart photobooth-app.

The plugin's queue and share tokens stay in `~/photobooth-data/photoz-gallery-sync/`; enabling the plugin again later
continues where it stopped. QR codes printed or shown by the plugin keep working as long as the gallery accepts them.
