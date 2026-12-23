# Raspberry Pi integration testing

Run this checklist on the real kiosk against a **staging** gallery before using the production gallery.
Automated tests (Docker/CI) cover the logic, the real photobooth-app 9.2.2 code and the pipx package lifecycle;
this checklist covers what needs the physical booth: camera, touchscreen UI, real networking, power loss, NTP and the real gallery.

Useful commands:

```bash
journalctl --user -u photobooth-app -f | grep -i photoz      # plugin log lines
sqlite3 ~/photobooth-data/photoz-gallery-sync/state.sqlite \
  "select status, count(*) from files group by status;"      # queue overview
sqlite3 ~/photobooth-data/photoz-gallery-sync/state.sqlite \
  "select origin, scope, local_status, remote_status from deletions;"
```

The Admin Center dashboard shows a **Photoz Gallery Sync** card with status, queue counts, last error,
warnings and retention mode.

## Preparation

1. Install the plugin with the README install command and configure it with the **staging** gallery URL, device ID and token.
2. Admin Center → Share: disable **check link connection** (otherwise QR codes are hidden offline; the
   plugin dashboard shows a warning while it is enabled).
3. Leave the Rclone synchronizer as it is for now, but make sure it does not point at the gallery's storage.
4. Leave retention disabled.

## Checklist

| # | Scenario | Steps | Expected |
|---|---|---|---|
| 1 | Single photo | Take a photo online. | Visible in staging gallery within seconds; original archived; dashboard pending = 0. |
| 2 | Collage | Take a 4-photo collage. | Collage + 4 hidden components + 4 originals in gallery with one job id, components ordered 0–3. |
| 3 | Filters | Apply 3 different filters to one photo. | Gallery has revisions 0–3 with distinct content; one original. |
| 4 | Rapid edits | Tap filters quickly in succession. | No revision has the wrong content; any skipped revision appears as a `revision_gaps` row. |
| 5 | Offline capture | Disconnect network (unplug/disable Wi-Fi). Take photos, a collage, apply filters, show QR codes. | Everything works locally; QR codes appear (`/share/<token>`). Dashboard shows paused "gallery unreachable". |
| 6 | Recovery | Reconnect. | Queue drains automatically; all revisions appear; QR codes from step 5 resolve in the gallery. |
| 7 | QR stability | Open the QR for one photo, apply a filter, reopen the QR; restart the service and reopen. | Same URL every time. |
| 8 | Bad credentials | Set a wrong token, take a photo. | Photo booth works; dashboard shows "authentication failed"; fix token → uploads resume. |
| 9 | Power loss | Take photos offline, pull the power plug, boot, reconnect. | Nothing lost; queue resumes. |
| 10 | Clock not synced | Boot offline (no NTP), take a photo, then connect. | Upload has `capture_time_trusted=false` or `corrected_after_sync`. |
| 11 | Kiosk deletion | Delete a single photo in the kiosk gallery. | Tombstone in gallery; photo gone there. |
| 12 | Collage deletion | Delete a collage in the kiosk gallery. | All 5 items removed locally; job tombstone in gallery. |
| 13 | Gallery deletion | Delete a photo in the gallery. | Removed from the kiosk within one sync interval; no deletion echoed back. |
| 14 | Resurrection | Delete in gallery while kiosk offline; edit the photo on the kiosk; reconnect. | Photo is deleted on kiosk; gallery does not republish it. |
| 15 | Revocation | Revoke a share token in the gallery, then edit that photo. | Token stays revoked. |
| 16 | Bulk clear | Admin Center → delete all media. | Nothing is deleted in the gallery; unarchived items still upload. |
| 17 | Retention dry run | Enable retention with dry run, grace 0 h. Wait one interval. | Log shows `[retention dry-run] would remove job …`; nothing deleted. |
| 18 | Retention | Disable dry run. | Only archived, older jobs removed locally (newest job kept); nothing deleted in gallery. |
| 19 | Disk pressure | Set min free space above current free space. | Archived jobs removed oldest-first; unarchived kept; "storage alert" if nothing is eligible. |
| 20 | Unsupported version | (Optional, test machine) install another photobooth-app version. | Plugin logs that it is disabled; photo booth works normally. |
| 21 | Package install | Run the README install command on the Pi. | Succeeds without sudo; `pipx runpip photobooth-app list` shows only the plugin added; dashboard card appears after restart. |
| 22 | Admin Center | Open the plugin configuration. | Settings appear as documented; the token is masked; note the exact menu label in the README. |
| 23 | Upgrade / rollback | Publish (or use) two versions; run the upgrade, then the specific-version command. | Each works; pending queue and share tokens survive; QR codes stay identical. |
| 24 | Uninstall | Run the README uninstall command (with `--leave-deps`), restart. | photobooth-app runs normally; `~/photobooth-data/photoz-gallery-sync/` is still there. |
| 25 | Offline repository | Disconnect the network after installing; restart and take photos. | No dependency on packages.robbmaclean.com at runtime. |

When everything passes, follow [migration-from-rclone.md](migration-from-rclone.md).
