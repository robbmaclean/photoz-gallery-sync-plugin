"""Plugin entry module.

photobooth-app v9 imports it through the ``photobooth11`` entry point declared in pyproject.toml and
instantiates the attribute named after the module in title case (``PhotozGallerySync``). The module name is
also the plugin's registered name, which the Admin Center shows as the configuration tab ("Photoz Gallery Sync").
This module only imports version-independent code, so an incompatible photobooth-app cannot break
discovery; the implementation is selected for the installed photobooth-app version.
"""

from .adapters.adapter_factory import PhotoboothAdapterFactory, detect_photobooth_version

PhotozGallerySync = PhotoboothAdapterFactory.plugin_class(detect_photobooth_version())
