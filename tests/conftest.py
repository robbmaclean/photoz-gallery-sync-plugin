from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
import requests

pytest.register_assert_rewrite("tests.adapter_contract")

from photoz_gallery_sync.core.api_client import GalleryClient
from photoz_gallery_sync.core.engine import SyncEngine
from photoz_gallery_sync.core.settings import SyncSettings
from photoz_gallery_sync.core.store import Store

from .fakes import FakeAdapter, FakeClock
from .mock_gallery import MockGallery


class Harness:
    """Wires a fake photobooth-app, a mock gallery and a real engine/store/client together."""

    def __init__(self, root: Path, gallery: MockGallery) -> None:
        self.root = root
        self.gallery = gallery
        self.clock = FakeClock()
        self.adapter = FakeAdapter(root / "app")
        self.settings = SyncSettings(
            gallery_base_url=gallery.base_url,
            device_id="booth-1",
            device_api_token="test-device-token",
            state_dir=root / "state",
            sync_interval_s=60,
        )
        self.engine: SyncEngine | None = None
        self.offline = False
        self.start()

    def start(self, **overrides) -> SyncEngine:
        if overrides:
            self.settings = replace(self.settings, **overrides)
        if self.engine:
            self.engine.store.close()
        self.store = Store(self.settings.state_dir / "state.sqlite")
        self.client = GalleryClient(
            self.settings.api_base_url, self.settings.device_id, self.settings.device_api_token, "9.2.2", "test", timeout=(2, 5)
        )
        real_request = self.client._session.request

        def request(*args, **kwargs):
            if self.offline:
                raise requests.ConnectionError("simulated offline")
            return real_request(*args, **kwargs)

        self.client._session.request = request
        self.engine = SyncEngine(self.settings, self.adapter, self.store, self.client, self.clock, plugin_version="test")
        self.adapter.engine = self.engine
        return self.engine

    def sync(self, cycles: int = 1) -> None:
        for _ in range(cycles):
            self.engine.run_once(force_periodic=True)

    def go_offline(self) -> None:
        self.offline = True

    def go_online(self) -> None:
        self.offline = False
        self.clock.advance(3600)  # let any backoff/pause expire

    @property
    def state(self):
        return self.gallery.state


@pytest.fixture
def gallery():
    with MockGallery() as g:
        yield g


@pytest.fixture
def h(tmp_path, gallery):
    harness = Harness(tmp_path, gallery)
    yield harness
    harness.store.close()
