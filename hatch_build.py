"""Build-time versioning (no version is stored in the repository).

CI sets ``APP_VERSION`` to "<GitVersion semVer> (<short sha>)", e.g. "1.4.0 (a1b2c3d)" or
"1.4.1-feature-x.3 (a1b2c3d)". Used by hatchling in two ways (see pyproject.toml):

- version source (``[tool.hatch.version] source = "code"``): ``__version__`` is the PEP 440 package version
  derived from the semVer: "1.4.0" stays "1.4.0"; pre-releases "1.4.1-feature-x.3" become "1.4.1.dev3+feature.x".
- wheel build hook: writes ``photoz_gallery_sync_plugin/_build_info.py`` (display version) into the wheel only.

Without ``APP_VERSION`` (local builds) the package version is "0.0.0+local" and the display version "local".
"""

from __future__ import annotations

import os
import re
import tempfile

DISPLAY_RE = re.compile(r"^[0-9A-Za-z.+() -]{1,80}$")
SEMVER_RE = re.compile(r"^(?P<release>\d+\.\d+\.\d+)(?:-(?P<pre>[0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")
LOCAL_PACKAGE_VERSION = "0.0.0+local"
LOCAL_DISPLAY_VERSION = "local"


def display_version(raw: str | None) -> str:
    """Validated display version, or the local fallback when unset."""
    value = (raw or "").strip()
    if not value:
        return LOCAL_DISPLAY_VERSION
    if not DISPLAY_RE.fullmatch(value):
        raise ValueError(f"APP_VERSION {value!r} contains characters outside [0-9A-Za-z.+() -] or is too long")
    return value


def package_version(raw: str | None) -> str:
    """PEP 440 package version from the leading semVer of APP_VERSION."""
    value = display_version(raw)
    if value == LOCAL_DISPLAY_VERSION:
        return LOCAL_PACKAGE_VERSION
    match = SEMVER_RE.fullmatch(value.split(" ", 1)[0])
    if not match:
        raise ValueError(f"APP_VERSION {value!r} does not start with a SemVer version (X.Y.Z or X.Y.Z-label.N)")
    if not match["pre"]:
        return match["release"]
    parts = match["pre"].lower().split(".")
    number = parts.pop() if len(parts) > 1 and parts[-1].isdigit() else "0"
    label = re.sub(r"[^a-z0-9]+", ".", ".".join(parts)).strip(".") or "pre"
    return f"{match['release']}.dev{int(number)}+{label}"


__version__ = package_version(os.environ.get("APP_VERSION"))

try:
    from hatchling.builders.hooks.plugin.interface import BuildHookInterface
except ImportError:  # imported by tests without hatchling
    BuildHookInterface = object  # type: ignore[assignment,misc]


class CustomBuildHook(BuildHookInterface):  # type: ignore[misc,valid-type]
    """Adds ``_build_info.py`` with the display version to the wheel (not to the source tree)."""

    def initialize(self, version: str, build_data: dict) -> None:
        if version == "editable":
            return  # editable/dev installs report "dev"
        display = display_version(os.environ.get("APP_VERSION"))
        handle, self._info_path = tempfile.mkstemp(suffix=".py")
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            fh.write(f'"""Generated at build time."""\n\nVERSION = {display!r}\n')
        build_data["force_include"][self._info_path] = "photoz_gallery_sync_plugin/_build_info.py"

    def finalize(self, version: str, build_data: dict, artifact_path: str) -> None:
        path = getattr(self, "_info_path", None)
        if path and os.path.exists(path):
            os.unlink(path)
