#!/usr/bin/env bash
# Install or update photoz-gallery-sync-plugin into photobooth-app's plugin directory.
# Usage: scripts/install.sh [PHOTOBOOTH_DATA_DIR]   (default: ~/photobooth-data)
set -euo pipefail

DATA_DIR="${1:-${PHOTOBOOTH_DATA:-$HOME/photobooth-data}}"
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/photoz_gallery_sync"
DEST_DIR="$DATA_DIR/plugins/photoz_gallery_sync"

if [[ ! -d "$DATA_DIR" ]]; then
  echo "photobooth-app data directory not found: $DATA_DIR" >&2
  exit 1
fi

mkdir -p "$DATA_DIR/plugins" "$DATA_DIR/photoz-gallery-sync/plugin-backups"
if [[ -d "$DEST_DIR" ]]; then
  # keep backups outside plugins/ so photobooth-app never discovers them
  backup="$DATA_DIR/photoz-gallery-sync/plugin-backups/photoz_gallery_sync-$(date +%Y%m%d-%H%M%S)"
  echo "Existing plugin found, keeping a copy at $backup"
  mv "$DEST_DIR" "$backup"
fi

cp -r "$SRC_DIR" "$DEST_DIR"
find "$DEST_DIR" -name '__pycache__' -type d -prune -exec rm -rf {} +
chmod -R go-w "$DEST_DIR"

# Plugin state and the config file (contains the device token) are private.
mkdir -p "$DATA_DIR/photoz-gallery-sync"
chmod 700 "$DATA_DIR/photoz-gallery-sync"
if [[ -f "$DATA_DIR/config/plugin_photoz_gallery_sync.json" ]]; then
  chmod 600 "$DATA_DIR/config/plugin_photoz_gallery_sync.json"
fi

echo "Installed to $DEST_DIR"
echo "Restart photobooth-app:  systemctl --user restart photobooth-app"
echo "Then enable and configure it in the Admin Center plugin configuration (Photoz Gallery Sync)."
