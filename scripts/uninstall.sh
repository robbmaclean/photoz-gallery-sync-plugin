#!/usr/bin/env bash
# Remove photoz-gallery-sync-plugin from photobooth-app.
# Usage: scripts/uninstall.sh [--purge] [PHOTOBOOTH_DATA_DIR]
#   --purge  also delete plugin state (queue, snapshots, share tokens) and its config file.
#            Unarchived photos still waiting in the queue are only kept in the snapshot directory!
set -euo pipefail

PURGE=0
if [[ "${1:-}" == "--purge" ]]; then
  PURGE=1
  shift
fi
DATA_DIR="${1:-${PHOTOBOOTH_DATA:-$HOME/photobooth-data}}"

rm -rf "$DATA_DIR/plugins/photoz_gallery_sync"
echo "Removed plugin code from $DATA_DIR/plugins/photoz_gallery_sync"

if [[ $PURGE -eq 1 ]]; then
  STATE_DB="$DATA_DIR/photoz-gallery-sync/state.sqlite"
  if command -v sqlite3 >/dev/null && [[ -f "$STATE_DB" ]]; then
    pending=$(sqlite3 "$STATE_DB" "select count(*) from files where status != 'archived' and status != 'cancelled';")
    if [[ "$pending" != "0" ]]; then
      echo "Refusing to purge: $pending files are not archived yet. Re-run after they are uploaded." >&2
      exit 1
    fi
  fi
  rm -rf "$DATA_DIR/photoz-gallery-sync"
  rm -f "$DATA_DIR/config/plugin_photoz_gallery_sync.json"*
  echo "Removed plugin state and configuration"
else
  echo "Plugin state kept in $DATA_DIR/photoz-gallery-sync (reinstalling resumes from it)"
fi

echo "Restart photobooth-app:  systemctl --user restart photobooth-app"
