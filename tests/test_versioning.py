"""Build-time version derivation (hatch_build.py): no version is stored in the repository."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import hatch_build  # noqa: E402


@pytest.mark.parametrize(
    ("app_version", "package", "display"),
    [
        (None, "0.0.0+local", "local"),
        ("", "0.0.0+local", "local"),
        ("1.4.0 (a1b2c3d)", "1.4.0", "1.4.0 (a1b2c3d)"),
        ("2.0.0", "2.0.0", "2.0.0"),
        ("1.4.1-feature-x.3 (a1b2c3d)", "1.4.1.dev3+feature.x", "1.4.1-feature-x.3 (a1b2c3d)"),
        ("1.4.1-PullRequest12.5 (a1b2c3d)", "1.4.1.dev5+pullrequest12", "1.4.1-PullRequest12.5 (a1b2c3d)"),
        ("1.4.1-beta (a1b2c3d)", "1.4.1.dev0+beta", "1.4.1-beta (a1b2c3d)"),
    ],
)
def test_versions(app_version, package, display):
    assert hatch_build.package_version(app_version) == package
    assert hatch_build.display_version(app_version) == display


@pytest.mark.parametrize("bad", ["1.2.3; rm -rf /", "x" * 81, "main (abc)", "1.2 (abc)"])
def test_invalid_versions_fail_the_build(bad):
    with pytest.raises(ValueError):
        hatch_build.package_version(bad)


def test_source_tree_holds_no_version():
    import photoz_gallery_sync_plugin

    assert photoz_gallery_sync_plugin.__version__ == "dev"  # editable/source install
    assert not (Path(photoz_gallery_sync_plugin.__file__).parent / "_build_info.py").exists()
