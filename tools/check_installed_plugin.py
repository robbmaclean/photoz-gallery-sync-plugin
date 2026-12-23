"""Inspects an installed photoz-gallery-sync-plugin inside a photobooth-app environment.

Run with the photobooth-app venv's interpreter (e.g. ``$PIPX_HOME/venvs/photobooth-app/bin/python``). It imports
photobooth-app the way the application does (native plugin discovery) in a temporary working directory and
prints a JSON report. Optional: add a duplicate copy in ./plugins/ and start the plugin with a test config.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import shutil
import sys
from pathlib import Path

PLUGIN_NAME = "photoz_gallery_sync_plugin.photoz_gallery_sync_plugin"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--duplicate-copy", action="store_true")
    parser.add_argument("--start", action="store_true", help="enable with an unreachable test gallery and run start/stop")
    args = parser.parse_args()

    args.data_dir.mkdir(parents=True, exist_ok=True)
    os.chdir(args.data_dir)
    if args.duplicate_copy:
        import photoz_gallery_sync_plugin

        target = Path("plugins/photoz_gallery_sync_plugin")
        if not target.exists():
            shutil.copytree(Path(photoz_gallery_sync_plugin.__file__).parent, target, ignore=shutil.ignore_patterns("__pycache__"))
    if args.start:
        Path("config").mkdir(exist_ok=True)
        Path("config/plugin_photoz_gallery_sync.json").write_text(
            json.dumps(
                {
                    "connection": {
                        "enabled": True,
                        "gallery_base_url": "http://127.0.0.1:9",
                        "device_id": "package-test",
                        "device_api_token": "package-test-token",
                    }
                }
            )
        )

    from photobooth.plugins import pm  # performs photobooth-app's plugin discovery

    plugin = pm.get_plugin(PLUGIN_NAME)
    report = {
        "photobooth_version": importlib.metadata.version("photobooth-app"),
        "plugin_version": importlib.metadata.version("photoz-gallery-sync-plugin"),
        "display_version": importlib.import_module("photoz_gallery_sync_plugin").__version__,
        "registered": plugin is not None,
        "class": type(plugin).__name__ if plugin else None,
        "copies": sum(1 for p in pm.get_plugins() if type(p).__module__.startswith("photoz_gallery_sync_plugin")),
        "configurable": False,
        "status": None,
    }
    if plugin is not None:
        from photobooth.container import container

        report["configurable"] = PLUGIN_NAME in container.pluginmanager_service.list_configurable_plugins()
        if args.start and hasattr(plugin, "start"):
            plugin.start()
            report["status"] = plugin._status
            plugin.stop()
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
