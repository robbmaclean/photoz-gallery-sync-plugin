"""Detects the installed photobooth-app version and selects the matching adapter/plugin implementation."""

from __future__ import annotations

import logging
from enum import Enum
from importlib.metadata import PackageNotFoundError, version

from .photobooth_adapter import PhotoboothAdapter

logger = logging.getLogger(__name__)

# Single source of the photobooth-app compatibility policy. The wheel's dependency in pyproject.toml
# (``photobooth-app==9.2.2``) must allow exactly these versions; tests/test_adapters.py enforces that.
VERIFIED_VERSIONS = frozenset({"9.2.2"})
SUPPORTED_MAJORS = frozenset({9})


class VersionSupport(Enum):
    VERIFIED = "verified"
    UNVERIFIED = "unverified"  # supported major version, not yet verified: disabled unless explicitly allowed
    UNSUPPORTED = "unsupported"


def detect_photobooth_version() -> str | None:
    try:
        return version("photobooth-app").lstrip("vV")
    except PackageNotFoundError:
        return None


def major_of(ver: str | None) -> int | None:
    try:
        return int(str(ver).split(".")[0])
    except (TypeError, ValueError):
        return None


def classify_version(ver: str | None) -> VersionSupport:
    if ver in VERIFIED_VERSIONS:
        return VersionSupport.VERIFIED
    if major_of(ver) in SUPPORTED_MAJORS:
        return VersionSupport.UNVERIFIED
    return VersionSupport.UNSUPPORTED


class PhotoboothAdapterFactory:
    @staticmethod
    def create(ver: str | None) -> PhotoboothAdapter | None:
        if major_of(ver) == 9:
            from .photobooth_v9_adapter import PhotoboothV9Adapter

            return PhotoboothV9Adapter(str(ver))
        return None

    @staticmethod
    def plugin_class(ver: str | None) -> type:
        """Plugin class registered with photobooth-app's plugin manager for this version."""
        if major_of(ver) == 9:
            try:
                from .photobooth_v9_plugin import PhotozGallerySyncV9

                return PhotozGallerySyncV9
            except Exception as exc:  # never break photobooth-app startup
                logger.error(f"photoz-gallery-sync: v9 integration could not be loaded ({exc}); plugin disabled")
        else:
            logger.error(f"photoz-gallery-sync: photobooth-app version {ver!r} is not supported; plugin disabled")
        from .inert_plugin import InertPlugin

        return InertPlugin
