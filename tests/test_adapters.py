from __future__ import annotations

import pytest

from photoz_gallery_sync_plugin.adapters.adapter_factory import PhotoboothAdapterFactory, VersionSupport, classify_version
from photoz_gallery_sync_plugin.adapters.inert_plugin import InertPlugin

from .adapter_contract import check_adapter_contract
from .fakes import FakeAdapter


def test_fake_adapter_satisfies_contract(tmp_path):
    adapter = FakeAdapter(tmp_path)

    def create_job():
        components, composite = adapter.capture_collage(2)
        return [c.identifier for c in components], composite.identifier

    check_adapter_contract(adapter, create_job)


@pytest.mark.parametrize(
    ("version", "expected"),
    [
        ("9.2.2", VersionSupport.VERIFIED),
        ("9.3.0", VersionSupport.UNVERIFIED),
        ("9.2.1", VersionSupport.UNVERIFIED),
        ("10.0.0", VersionSupport.UNSUPPORTED),
        ("8.5.0", VersionSupport.UNSUPPORTED),
        (None, VersionSupport.UNSUPPORTED),
        ("garbage", VersionSupport.UNSUPPORTED),
    ],
)
def test_version_classification(version, expected):
    assert classify_version(version) is expected


@pytest.mark.parametrize("version", ["10.0.0", "8.5.0", None])
def test_unsupported_versions_register_an_inert_plugin(version):
    assert PhotoboothAdapterFactory.plugin_class(version) is InertPlugin
    assert PhotoboothAdapterFactory.create(version) is None
    assert not [name for name in dir(InertPlugin) if not name.startswith("_")]  # implements no hooks


def test_package_dependency_matches_verified_versions():
    import tomllib
    from pathlib import Path

    from photoz_gallery_sync_plugin.adapters.adapter_factory import SUPPORTED_MAJORS, VERIFIED_VERSIONS

    project = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())["project"]
    pins = [d for d in project["dependencies"] if d.startswith("photobooth-app")]
    assert pins == [f"photobooth-app>={m},<{m + 1}" for m in sorted(SUPPORTED_MAJORS)], "keep pyproject dependency and SUPPORTED_MAJORS in sync"
    assert all(int(v.split(".")[0]) in SUPPORTED_MAJORS for v in VERIFIED_VERSIONS)
    assert project["entry-points"]["photobooth11"] == {"photoz_gallery_sync_plugin": "photoz_gallery_sync_plugin.photoz_gallery_sync_plugin"}


def test_second_registration_is_rejected_the_way_photobooth_skips_broken_plugins(monkeypatch):
    from photoz_gallery_sync_plugin.adapters import single_instance

    monkeypatch.setattr(single_instance, "_instance_created", False)
    InertPlugin()
    with pytest.raises(AttributeError):  # photobooth-app v9 catches AttributeError and skips the duplicate
        InertPlugin()
