"""Validates a release tag against the package version. Prints ``version=X.Y.Z`` for $GITHUB_OUTPUT.

Usage: python3 tools/check_release_tag.py v1.2.3
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

INIT = Path(__file__).resolve().parents[1] / "photoz_gallery_sync_plugin" / "__init__.py"


def package_version() -> str:
    match = re.search(r'^__version__ = "([^"]+)"$', INIT.read_text(), re.MULTILINE)
    if not match:
        raise SystemExit(f"__version__ not found in {INIT}")
    return match.group(1)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    tag, version = argv[1], package_version()
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        print(f"error: package version {version!r} is not a stable MAJOR.MINOR.PATCH version", file=sys.stderr)
        return 1
    if tag != f"v{version}":
        print(f"error: tag {tag!r} does not match package version {version!r} (expected tag v{version})", file=sys.stderr)
        return 1
    print(f"version={version}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
