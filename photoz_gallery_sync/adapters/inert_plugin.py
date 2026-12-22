"""Registered instead of the real plugin on unsupported photobooth-app versions.

It implements no hooks, so photobooth-app runs normally while plugin state on disk is left untouched.
"""


class InertPlugin:
    def __str__(self) -> str:
        return "Photoz Gallery Sync (disabled: unsupported photobooth-app version)"
