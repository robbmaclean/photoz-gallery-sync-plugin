"""Integration tests against the real photobooth-app v9 code (plugin discovery, hooks, database, services).

Runs only where photobooth-app is installed, e.g.:
    uv venv .venv-pb --python 3.13 && uv pip install --python .venv-pb "photobooth-app==9.2.2" pytest
    .venv-pb/bin/python -m pytest tests/test_photobooth_v9_integration.py
photobooth-app creates its data folders in the current directory on import, so the tests run in a temp dir.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from .adapter_contract import check_adapter_contract
from .mock_gallery import MockGallery

pytestmark = [
    pytest.mark.photobooth,
    pytest.mark.skipif(importlib.util.find_spec("photobooth") is None, reason="photobooth-app is not installed"),
]

PLUGIN_NAME = "photoz_gallery_sync.photoz_gallery_sync"
REPO_PACKAGE = Path(__file__).resolve().parents[1] / "photoz_gallery_sync"


def wait_for(condition, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.05)
    raise AssertionError("condition not met in time")


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    workdir = tmp_path_factory.mktemp("photobooth-data")
    previous_cwd = os.getcwd()
    os.chdir(workdir)
    gallery = MockGallery().__enter__()
    try:
        shutil.copytree(REPO_PACKAGE, workdir / "plugins" / "photoz_gallery_sync", ignore=shutil.ignore_patterns("__pycache__"))
        (workdir / "config").mkdir()
        (workdir / "config" / "plugin_photoz_gallery_sync.json").write_text(
            json.dumps(
                {
                    "connection": {
                        "enabled": True,
                        "gallery_base_url": gallery.base_url,
                        "device_id": "booth-1",
                        "device_api_token": "test-device-token",
                        "sync_interval_seconds": 15,
                    }
                }
            )
        )

        from photobooth.database.database import create_db_and_tables

        create_db_and_tables()
        from photobooth.container import container
        from photobooth.database.models import Mediaitem
        from photobooth.plugins import pm

        container._container_started = True  # services are not needed; the adapter only checks readiness

        def add_item(job, media_type="image", show=True, original=True):
            name = f"{uuid.uuid4().hex}.jpg"
            processed = Path("media/processed_full") / name
            processed.write_bytes(os.urandom(1500))
            captured = None
            if original:
                captured = Path("media/camera_original") / name
                captured.write_bytes(os.urandom(3000))
            item = Mediaitem(
                id=uuid.uuid4(),
                job_identifier=job,
                media_type=media_type,
                processed=processed,
                captured_original=captured,
                pipeline_config={},
                show_in_gallery=show,
            )
            container.mediacollection_service.add_item(item)
            return item

        def add_collage(n=2):
            job = uuid.uuid4()
            components = [add_item(job, show=False) for _ in range(n)]
            collage = add_item(job, media_type="collage", original=False)
            return components, collage

        yield SimpleNamespace(container=container, pm=pm, gallery=gallery, add_item=add_item, add_collage=add_collage, workdir=workdir)
    finally:
        plugin = __import__("photobooth.plugins", fromlist=["pm"]).pm.get_plugin(PLUGIN_NAME)
        if plugin:
            plugin.stop()
        gallery.__exit__(None, None, None)
        os.chdir(previous_cwd)


def test_plugin_is_discovered_from_plugins_dir(app):
    from photoz_gallery_sync.adapters.photobooth_v9_plugin import PhotozGallerySyncV9

    plugin = app.pm.get_plugin(PLUGIN_NAME)
    assert isinstance(plugin, PhotozGallerySyncV9)
    assert PLUGIN_NAME in app.container.pluginmanager_service.list_configurable_plugins()
    schema = plugin._config.get_schema()
    assert "connection" in schema["properties"]
    assert plugin._config.get_current()["connection"]["device_api_token"] == "************"


def test_v9_adapter_satisfies_contract(app):
    from photoz_gallery_sync.adapters.photobooth_v9_adapter import PhotoboothV9Adapter

    adapter = PhotoboothV9Adapter("9.2.2")

    def create_job():
        components, collage = app.add_collage(2)
        return [str(c.id) for c in components], str(collage.id)

    check_adapter_contract(adapter, create_job)


def test_end_to_end_with_real_hooks(app):
    plugin = app.pm.get_plugin(PLUGIN_NAME)
    plugin.start()
    assert plugin._status.startswith("running"), plugin._status
    assert any("check link connection" in w for w in plugin._warnings)  # upstream default hides offline QR codes
    state = app.gallery.state
    service = app.container.mediacollection_service

    # capture + QR link through the real hook caller (as the share router does)
    item = app.add_item(uuid.uuid4())
    links = [link for links in app.pm.hook.get_share_links(filepath_local=item.processed, identifier=item.id, revision=0) for link in links]
    assert len(links) == 1 and links[0].startswith(f"{app.gallery.base_url}/share/")
    wait_for(lambda: (str(item.id), 0) in state.processed and any(k[0] == str(item.id) for k in state.originals))
    wait_for(lambda: str(item.id) in state.tokens)

    # apply a filter the way the filter router does: overwrite file, change config, update_item
    item.processed.write_bytes(os.urandom(1500))
    item.pipeline_config = {"image_filter": "test"}
    service.update_item(item)
    assert item.revision == 1
    wait_for(lambda: (str(item.id), 1) in state.processed)
    assert state.processed_content[(str(item.id), 1)] == item.processed.read_bytes()
    assert len([k for k in state.originals if k[0] == str(item.id)]) == 1

    # collage: all five items uploaded with shared job id, deleting the collage removes the whole job
    components, collage = app.add_collage(4)
    wait_for(lambda: all((str(m.id), 0) in state.processed for m in [*components, collage]))
    assert {state.media[str(m.id)]["job_identifier"] for m in [*components, collage]} == {str(collage.job_identifier)}
    service.delete_item(service.get_item(collage.id, False))
    wait_for(lambda: service.get_items_relto_job(collage.job_identifier) == [])
    wait_for(lambda: any(d["identifier"] == str(collage.job_identifier) and d["scope"] == "job" for d in state.received_deletions))

    # single deletion through the application propagates as a media tombstone
    service.delete_item(service.get_item(item.id, False))
    wait_for(lambda: any(d["identifier"] == str(item.id) for d in state.received_deletions))

    # gallery-side deletion is applied locally through the application's delete mechanism
    other = app.add_item(uuid.uuid4())
    wait_for(lambda: (str(other.id), 0) in state.processed)
    state.delete_from_gallery("media", str(other.id))
    plugin._engine._last_periodic = None  # trigger the periodic deletion pull now
    plugin._engine.wake()
    wait_for(lambda: not any(m.id == other.id for m in service.list_items()))
    deletions_sent = len(state.received_deletions)

    # bulk clear is local-only
    app.add_item(uuid.uuid4())
    service.clear_all()
    plugin._engine._last_periodic = None
    plugin._engine.wake()
    time.sleep(1)
    assert len(state.received_deletions) == deletions_sent

    stats = app.pm.hook.get_stats()
    assert any(s and s.name == "Photoz Gallery Sync" for s in stats)
    plugin.stop()
