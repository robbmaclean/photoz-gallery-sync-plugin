"""Photoz Gallery Sync: photobooth-app plugin that archives media to the Photoz gallery."""


def _build_version() -> str:
    # _build_info.py only exists inside built wheels (written by hatch_build.py); no version lives in the source tree
    try:
        from ._build_info import VERSION
    except ImportError:
        return "dev"
    return VERSION


__version__ = _build_version()
