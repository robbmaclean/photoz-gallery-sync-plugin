"""Build-time versioning (no version is stored in the repository).

CI sets (see .github/workflows/ci.yml):
- ``APP_VERSION``: "<GitVersion semVer> (<short sha>)", e.g. "1.4.0 (a1b2c3d)" or "1.4.0-qr-codes.1 (a1b2c3d)"
- ``APP_BRANCH``: the branch being built, e.g. "feature/qr-codes"
- ``APP_BUILD_NUMBER``: the workflow run number (unique per run)

Package (PEP 440) version, used by hatchling as version source (``[tool.hatch.version] source = "code"``):
- release (no SemVer pre-release, i.e. main):   "1.4.0"
- pre-release on release/* or hotfix/*:         "1.4.0rc<build>"
- pre-release on any other branch:              "1.4.0.dev<build>+<branch label>", e.g. "1.4.0.dev57+qr.codes"
SemVer pre-release text cannot be used as-is (PEP 440 only knows a/b/rc/dev); GitVersion's own pre-release
number does not change between commits, so the run number makes every pre-release unique. pip only installs
pre-releases when the exact version is requested.

The wheel build hook writes ``photoz_gallery_sync_plugin/_build_info.py`` with the display version
"<package version> (<short sha>)" into the wheel only. Without ``APP_VERSION`` (local builds) the package version is
"0.0.0+local" and the display version "local".
"""

from __future__ import annotations

import os
import re
import tempfile

DISPLAY_RE = re.compile(r"^[0-9A-Za-z.+() -]{1,80}$")
SEMVER_RE = re.compile(r"^(?P<release>\d+\.\d+\.\d+)(?:-(?P<pre>[0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")
BRANCH_RE = re.compile(r"^[0-9A-Za-z._/-]{1,200}$")
RC_BRANCH_RE = re.compile(r"^(release|hotfix)/")
LOCAL_PACKAGE_VERSION = "0.0.0+local"
LOCAL_DISPLAY_VERSION = "local"


def _app_version(raw: str | None) -> str:
    value = (raw or "").strip()
    if value and not DISPLAY_RE.fullmatch(value):
        raise ValueError(f"APP_VERSION {value!r} contains characters outside [0-9A-Za-z.+() -] or is too long")
    return value


def package_version(raw: str | None, branch: str | None = None, build_number: str | None = None) -> str:
    """PEP 440 package version from the leading semVer of APP_VERSION, the branch and the build number."""
    value = _app_version(raw)
    if not value:
        return LOCAL_PACKAGE_VERSION
    match = SEMVER_RE.fullmatch(value.split(" ", 1)[0])
    if not match:
        raise ValueError(f"APP_VERSION {value!r} does not start with a SemVer version (X.Y.Z or X.Y.Z-label.N)")
    if not match["pre"]:
        return match["release"]
    branch = (branch or "").strip()
    if branch and not BRANCH_RE.fullmatch(branch):
        raise ValueError(f"APP_BRANCH {branch!r} is not a valid branch name")
    build = (build_number or "").strip()
    if build and not build.isdigit():
        raise ValueError(f"APP_BUILD_NUMBER {build!r} must be a number")
    parts = match["pre"].lower().split(".")
    gitversion_number = parts.pop() if len(parts) > 1 and parts[-1].isdigit() else "0"
    number = int(build or gitversion_number)
    if RC_BRANCH_RE.match(branch):
        return f"{match['release']}rc{number}"
    label = re.sub(r"[^a-z0-9]+", ".", ".".join(parts)).strip(".") or "pre"
    return f"{match['release']}.dev{number}+{label}"


def display_version(raw: str | None, branch: str | None = None, build_number: str | None = None) -> str:
    """'<package version> (<short sha>)' as shown on the dashboard and sent to the gallery; 'local' when unset."""
    value = _app_version(raw)
    if not value:
        return LOCAL_DISPLAY_VERSION
    package = package_version(value, branch, build_number)
    rest = value.split(" ", 1)[1].strip() if " " in value else ""
    return f"{package} {rest}" if rest else package


def _from_env(fn):
    return fn(os.environ.get("APP_VERSION"), os.environ.get("APP_BRANCH"), os.environ.get("APP_BUILD_NUMBER"))


__version__ = _from_env(package_version)
try:
    from hatchling.builders.hooks.plugin.interface import BuildHookInterface
except ImportError:  # imported by tests without hatchling
    BuildHookInterface = object  # type: ignore[assignment,misc]


class CustomBuildHook(BuildHookInterface):  # type: ignore[misc,valid-type]
    """Adds ``_build_info.py`` with the display version to the wheel (not to the source tree)."""

    def initialize(self, version: str, build_data: dict) -> None:
        if version == "editable":
            return  # editable/dev installs report "dev"
        display = _from_env(display_version)
        handle, self._info_path = tempfile.mkstemp(suffix=".py")
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            fh.write(f'"""Generated at build time."""\n\nVERSION = {display!r}\n')
        build_data["force_include"][self._info_path] = "photoz_gallery_sync_plugin/_build_info.py"

    def finalize(self, version: str, build_data: dict, artifact_path: str) -> None:
        path = getattr(self, "_info_path", None)
        if path and os.path.exists(path):
            os.unlink(path)
