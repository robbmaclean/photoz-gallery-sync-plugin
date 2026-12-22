"""Prevents a second registration of this plugin in one photobooth-app process.

photobooth-app v9 imports installed entry-point plugins and then every package in ``./plugins/``. If a
directory copy with the same module name exists, the import returns the already-imported module and
photobooth-app would register it twice, which raises ``ValueError`` in pluggy and stops the application.
photobooth-app skips a plugin whose constructor raises ``AttributeError`` (it treats it as broken), so the
second instantiation raises that instead and the first registration keeps working.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

_instance_created = False


def claim_single_instance() -> None:
    global _instance_created
    if _instance_created:
        message = (
            "photoz-gallery-sync-plugin is discovered twice (installed package and a copy in ./plugins/). "
            "The duplicate is ignored; remove ~/photobooth-data/plugins/photoz_gallery_sync_plugin."
        )
        logger.error(message)
        raise AttributeError(message)
    _instance_created = True
