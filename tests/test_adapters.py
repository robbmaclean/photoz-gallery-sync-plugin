from __future__ import annotations

import pytest

from photoz_gallery_sync.adapters.adapter_factory import PhotoboothAdapterFactory, VersionSupport, classify_version
from photoz_gallery_sync.adapters.inert_plugin import InertPlugin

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
