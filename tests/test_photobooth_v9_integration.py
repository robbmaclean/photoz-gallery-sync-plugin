"""Integration tests against the real photobooth-app v9 code (plugin discovery, hooks, database, services).

Runs in the Docker dev environment (``docker compose run --rm integration``), where photobooth-app 9.2.2 is
installed and this project is installed in editable mode, so photobooth-app discovers the plugin through its
real ``photobooth11`` entry point. A duplicate copy in ``./plugins/`` is added to check it is ignored safely.
photobooth-app creates its data folders in the current directory on import, so the tests run in a temp dir.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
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
    pytest.mark.skipif(
        not any(ep.name == "photoz_gallery_sync_plugin" for ep in importlib.metadata.entry_points(group="photobooth11")),
        reason="project is not installed (pip install -e .), so the entry point cannot be discovered",
    ),
]

PLUGIN_NAME = "photoz_gallery_sync_plugin.photoz_gallery_sync_plugin"
REPO_PACKAGE = Path(__file__).resolve().parents[1] / "photoz_gallery_sync_plugin"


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
        shutil.copytree(REPO_PACKAGE, workdir / "plugins" / "photoz_gallery_sync_plugin", ignore=shutil.ignore_patterns("__pycache__"))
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


def test_plugin_is_discovered_once_through_entry_point(app):
    from photoz_gallery_sync_plugin.adapters.photobooth_v9_plugin import PhotozGallerySyncV9

    plugin = app.pm.get_plugin(PLUGIN_NAME)
    assert isinstance(plugin, PhotozGallerySyncV9)
    assert [p for p in app.pm.get_plugins() if isinstance(p, PhotozGallerySyncV9)] == [plugin]  # duplicate dir copy ignored
    assert PLUGIN_NAME in app.container.pluginmanager_service.list_configurable_plugins()
    schema = plugin._config.get_schema()
    assert "connection" in schema["properties"]
    assert plugin._config.get_current()["connection"]["device_api_token"] == "************"


def test_v9_adapter_satisfies_contract(app):
    from photoz_gallery_sync_plugin.adapters.photobooth_v9_adapter import PhotoboothV9Adapter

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
    # the kiosk asks for the QR code of the presented (finished) collage after its upload; that token must open it
    hook_links = app.pm.hook.get_share_links(filepath_local=collage.processed, identifier=collage.id, revision=0)
    token = [link for links in hook_links for link in links][0].rsplit("/", 1)[1]
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    wait_for(lambda: state.tokens.get(str(collage.id)) == token_hash)
    job_uploads = [u for u in state.uploads if u["job_identifier"] == str(collage.job_identifier)]
    carriers = [(u["identifier"], u["media_type"], u["file_role"]) for u in job_uploads if u.get("photo_share_token_hash") == token_hash]
    assert carriers and set(carriers) == {(str(collage.id), "collage", "processed")}
    wait_for(lambda: plugin._engine.store.get_token(str(collage.id))["status"] == "registered")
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


def test_changed_hook_signature_registers_inert_plugin_instead_of_crashing(app, monkeypatch):
    from photoz_gallery_sync_plugin.adapters import photobooth_v9_plugin
    from photoz_gallery_sync_plugin.adapters.adapter_factory import PhotoboothAdapterFactory
    from photoz_gallery_sync_plugin.adapters.inert_plugin import InertPlugin

    assert photobooth_v9_plugin.hookimpl_mismatches() == []
    assert PhotoboothAdapterFactory.plugin_class("9.2.2") is photobooth_v9_plugin.PhotozGallerySyncV9

    def collection_files_updated(self, files, argument_a_future_release_removed):
        pass

    collection_files_updated.__dict__.update(photobooth_v9_plugin.PhotozGallerySyncV9.collection_files_updated.__dict__)
    monkeypatch.setattr(photobooth_v9_plugin.PhotozGallerySyncV9, "collection_files_updated", collection_files_updated)
    assert photobooth_v9_plugin.hookimpl_mismatches()
    assert PhotoboothAdapterFactory.plugin_class("9.9.9") is InertPlugin
