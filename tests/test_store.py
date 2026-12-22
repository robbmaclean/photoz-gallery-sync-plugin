"""Plugin state schema versioning: upgrades keep pending work, rollbacks never corrupt newer state."""

from __future__ import annotations

import sqlite3

import pytest

from photoz_gallery_sync_plugin.core import store as store_module
from photoz_gallery_sync_plugin.core.store import StateVersionError, Store


def test_migration_preserves_queue_and_keeps_backup(tmp_path, monkeypatch):
    path = tmp_path / "state.sqlite"
    s = Store(path)
    s.add_deletion(operation_id="op-1", origin="kiosk", scope="media", target="m", remote_status="pending")
    s.close()

    monkeypatch.setattr(store_module, "SCHEMA_VERSION", 2)
    monkeypatch.setattr(store_module, "MIGRATIONS", {2: ["ALTER TABLE events ADD COLUMN note TEXT"]})
    s = Store(path)
    assert s.get_meta("schema_version") == "2"
    assert s.get_deletion("op-1")["remote_status"] == "pending"
    s.close()
    backup = sqlite3.connect(tmp_path / "state.sqlite.schema1.bak")
    assert backup.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()[0] == "1"
    backup.close()


def test_rollback_to_older_release_can_read_additive_schema(tmp_path, monkeypatch):
    path = tmp_path / "state.sqlite"
    monkeypatch.setattr(store_module, "SCHEMA_VERSION", 2)
    monkeypatch.setattr(store_module, "MIGRATIONS", {2: ["ALTER TABLE events ADD COLUMN note TEXT"]})
    Store(path).close()
    monkeypatch.setattr(store_module, "SCHEMA_VERSION", 1)
    s = Store(path)
    assert s.get_meta("schema_version") == "2"  # never downgraded
    s.close()


def test_older_release_refuses_incompatible_newer_state(tmp_path, monkeypatch):
    path = tmp_path / "state.sqlite"
    s = Store(path)
    s.set_meta("min_reader_version", "3")
    s.set_meta("schema_version", "3")
    s.close()
    with pytest.raises(StateVersionError):
        Store(path)
    raw = sqlite3.connect(path)
    assert raw.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()[0] == "3"
    raw.close()
