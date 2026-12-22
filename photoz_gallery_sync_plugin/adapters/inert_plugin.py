"""Registered instead of the real plugin on unsupported photobooth-app versions.

It implements no hooks, so photobooth-app runs normally while plugin state on disk is left untouched.
"""

from .single_instance import claim_single_instance


class InertPlugin:
    def __init__(self) -> None:
        claim_single_instance()

    def __str__(self) -> str:
        return "Photoz Gallery Sync (disabled: unsupported photobooth-app version)"
