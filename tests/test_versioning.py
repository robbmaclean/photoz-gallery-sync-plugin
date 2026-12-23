"""Build-time version derivation (hatch_build.py): no version is stored in the repository."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import hatch_build  # noqa: E402


@pytest.mark.parametrize(
    ("app_version", "branch", "build", "package", "display"),
    [
        (None, None, None, "0.0.0+local", "local"),
        ("", "feature/x", "5", "0.0.0+local", "local"),
        ("1.4.0 (a1b2c3d)", "main", "57", "1.4.0", "1.4.0 (a1b2c3d)"),
        ("2.0.0", None, None, "2.0.0", "2.0.0"),
        ("1.4.0-qr-codes.1 (a1b2c3d)", "feature/qr-codes", "57", "1.4.0.dev57+qr.codes", "1.4.0.dev57+qr.codes (a1b2c3d)"),
        ("1.3.1-Robb-Try-This.1 (a1b2c3d)", "Robb/Try_This", "8", "1.3.1.dev8+robb.try.this", "1.3.1.dev8+robb.try.this (a1b2c3d)"),
        ("1.4.0-beta.1 (a1b2c3d)", "release/1.4.0", "57", "1.4.0rc57", "1.4.0rc57 (a1b2c3d)"),
        ("1.3.1-hotfix-upload-crash.1 (a1b2c3d)", "hotfix/upload-crash", "58", "1.3.1rc58", "1.3.1rc58 (a1b2c3d)"),
        ("1.4.1-PullRequest12.5 (a1b2c3d)", "12/merge", None, "1.4.1.dev5+pullrequest12", "1.4.1.dev5+pullrequest12 (a1b2c3d)"),
        ("1.4.1-beta (a1b2c3d)", None, None, "1.4.1.dev0+beta", "1.4.1.dev0+beta (a1b2c3d)"),
    ],
)
def test_versions(app_version, branch, build, package, display):
    assert hatch_build.package_version(app_version, branch, build) == package
    assert hatch_build.display_version(app_version, branch, build) == display


def test_every_run_of_a_branch_gets_a_new_version():
    # GitVersion keeps "-label.1" for every commit on a branch; the run number makes each pre-release unique
    versions = {hatch_build.package_version("1.4.0-qr-codes.1 (x)", "feature/qr-codes", str(run)) for run in (57, 58, 59)}
    assert len(versions) == 3


@pytest.mark.parametrize(
    ("app_version", "branch", "build"),
    [
        ("1.2.3; rm -rf /", None, None),
        ("x" * 81, None, None),
        ("main (abc)", None, None),
        ("1.2 (abc)", None, None),
        ("1.2.3-x.1 (abc)", "feature/$(id)", "5"),
        ("1.2.3-x.1 (abc)", "feature/x", "5a"),
    ],
)
def test_invalid_inputs_fail_the_build(app_version, branch, build):
    with pytest.raises(ValueError):
        hatch_build.package_version(app_version, branch, build)


def test_source_tree_holds_no_version():
    import photoz_gallery_sync_plugin

    assert photoz_gallery_sync_plugin.__version__ == "dev"  # editable/source install
    assert not (Path(photoz_gallery_sync_plugin.__file__).parent / "_build_info.py").exists()
