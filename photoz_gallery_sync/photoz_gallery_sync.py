"""Entry module discovered by photobooth-app at ``./plugins/photoz_gallery_sync/photoz_gallery_sync.py``.

photobooth-app instantiates the attribute named after the module in title case (``PhotozGallerySync``).
The implementation is selected for the installed photobooth-app version.
"""

from .adapters.adapter_factory import PhotoboothAdapterFactory, detect_photobooth_version

PhotozGallerySync = PhotoboothAdapterFactory.plugin_class(detect_photobooth_version())
