"""Deletion, tombstone and retention acceptance tests (plan sections 14, 15, 18)."""

from __future__ import annotations

import shutil


def test_kiosk_deletion_propagates_to_gallery(h):
    item = h.adapter.capture_image()
    h.sync()
    h.adapter.app_delete(item.identifier)
    h.sync()
    assert h.state.received_deletions == [
        {"operation_id": h.state.received_deletions[0]["operation_id"], "device_id": "booth-1", "scope": "media", "identifier": item.identifier}
    ]
    assert item.identifier in h.state.tombstoned_media
    assert h.engine.stats()["deletions_pending_remote"] == 0


def test_kiosk_deletion_cancels_pending_uploads(h):
    h.go_offline()
    item = h.adapter.capture_image()
    h.adapter.apply_filter(item.identifier)
    h.adapter.app_delete(item.identifier)
    h.go_online()
    h.sync()
    assert h.state.uploads == []
    assert not any((h.settings.state_dir / "snapshots").iterdir())
    assert len(h.state.received_deletions) == 1


def test_collage_deletion_removes_complete_capture_job(h):
    components, collage = h.adapter.capture_collage(4)
    h.sync()
    h.adapter.app_delete(collage.identifier)
    h.sync()
    assert h.adapter.items == {}
    assert not any(h.adapter.cache_dir.iterdir())  # orphaned cache files cleaned up
    assert [(d["scope"], d["identifier"]) for d in h.state.received_deletions] == [("job", collage.job_identifier)]


def test_gallery_deletion_propagates_to_kiosk_without_feedback(h):
    components, collage = h.adapter.capture_collage(2)
    single = h.adapter.capture_image()
    h.sync()
    h.state.delete_from_gallery("job", collage.job_identifier)
    h.sync()
    assert set(h.adapter.items) == {single.identifier}
    assert h.state.received_deletions == []  # gallery deletions are never echoed back
    h.sync()
    assert h.state.received_deletions == []


def test_deletion_feed_cursor_is_persisted(h):
    for _ in range(3):
        h.adapter.capture_image()
    h.sync()
    targets = list(h.adapter.items)
    h.state.delete_from_gallery("media", targets[0])
    h.sync()
    assert h.store.get_meta("deletion_cursor") == "c1"
    h.state.delete_from_gallery("media", targets[1])
    h.start()
    h.sync()
    assert set(h.adapter.items) == {targets[2]}
    assert h.store.get_meta("deletion_cursor") == "c2"


def test_deleted_items_cannot_be_resurrected_by_backup_or_old_queue(h):
    item = h.adapter.capture_image()
    h.sync()
    # take a "backup" of the plugin state and app media before deletion
    backup = h.root / "backup"
    shutil.copytree(h.settings.state_dir, backup / "state")
    saved = dict(h.adapter.items)
    shutil.copy(item.processed, backup / "processed")

    h.adapter.apply_filter(item.identifier)  # revision 1 queued but never uploaded
    h.go_offline()
    h.sync()
    h.go_online()
    h.state.delete_from_gallery("media", item.identifier)

    # restore the old microSD backup: old queue + old media
    h.store.close()
    shutil.rmtree(h.settings.state_dir)
    shutil.copytree(backup / "state", h.settings.state_dir)
    h.adapter.items = saved
    shutil.copy(backup / "processed", item.processed)
    h.start()
    h.adapter.apply_filter(item.identifier)  # an edit after restore would try to upload again
    h.sync(2)

    assert item.identifier not in h.adapter.items
    assert [u["revision"] for u in h.state.uploads if u["identifier"] == item.identifier and u["file_role"] == "processed"] == [0]


def test_upload_of_tombstoned_item_is_terminal(h):
    h.go_offline()
    item = h.adapter.capture_image()
    h.state.tombstoned_media.add(item.identifier)
    h.go_online()
    h.sync(2)
    assert all(f["status"] == "cancelled" for f in h.store.files_for(item.identifier))
    assert item.identifier not in h.adapter.items


def test_bulk_local_clear_does_not_delete_remote_archive(h):
    h.go_offline()
    items = [h.adapter.capture_image() for _ in range(2)]
    h.adapter.clear_all()
    h.go_online()
    h.sync()
    assert h.state.received_deletions == []
    # unarchived media is still uploaded from plugin snapshots
    assert {u["identifier"] for u in h.state.uploads} == {i.identifier for i in items}
    assert all(h.store.get_media(i.identifier)["local_state"] == "missing" for i in items)


def test_kiosk_deletion_after_crash_before_hook_is_not_assumed(h):
    item = h.adapter.capture_image()
    h.adapter.engine = None  # crash between DB delete and hook
    h.adapter.app_delete(item.identifier)
    h.adapter.engine = h.engine
    h.sync()
    assert h.state.received_deletions == []
    assert h.store.get_media(item.identifier)["local_state"] == "missing"


# ------------------------------------------------------------------ retention


def enable_retention(h, **kw):
    h.start(retention_enabled=True, retention_dry_run=False, retention_grace_hours=0, **kw)


def test_retention_removes_archived_media_locally_only(h):
    old = h.adapter.capture_image()
    h.adapter.capture_image()  # most recent job stays protected
    h.sync()
    h.clock.advance(3600)
    enable_retention(h)
    h.sync()
    assert old.identifier not in h.adapter.items
    assert len(h.adapter.items) == 1
    assert h.state.received_deletions == []
    assert not h.store.is_tombstoned(old.identifier, old.job_identifier)
    assert not (h.adapter.recycle_dir() / old.captured_original.name).exists()  # recycle copy removed


def test_retention_never_deletes_unarchived_media(h):
    h.go_offline()
    h.adapter.capture_image()
    h.adapter.capture_image()
    h.clock.advance(3600 * 48)
    enable_retention(h, min_free_space_percent=100)  # extreme disk pressure
    h.go_offline()
    h.sync()
    assert len(h.adapter.items) == 2
    assert h.engine.storage_alert


def test_retention_respects_grace_period_and_dry_run(h):
    old = h.adapter.capture_image()
    h.adapter.capture_image()
    h.sync()
    h.clock.advance(3600)
    h.start(retention_enabled=True, retention_dry_run=False, retention_grace_hours=24)
    h.sync()
    assert old.identifier in h.adapter.items
    h.clock.advance(3600 * 24)
    h.start(retention_enabled=True, retention_dry_run=True, retention_grace_hours=24)
    h.sync()
    assert old.identifier in h.adapter.items


def test_retention_ignores_grace_under_disk_pressure(h):
    old = h.adapter.capture_image()
    h.adapter.capture_image()
    h.sync()
    h.clock.advance(3600)
    h.start(retention_enabled=True, retention_dry_run=False, retention_grace_hours=24, min_free_space_percent=100)
    h.sync()
    assert old.identifier not in h.adapter.items


def test_retention_requires_trusted_clock_for_grace(h):
    old = h.adapter.capture_image()
    h.adapter.capture_image()
    h.sync()
    h.clock.advance(3600 * 48)
    h.clock.trusted = False
    enable_retention(h)
    h.sync()
    assert old.identifier in h.adapter.items


def test_retention_protects_active_and_recent_jobs(h):
    old = h.adapter.capture_image()
    h.adapter.capture_image()
    h.sync()
    enable_retention(h)
    h.adapter.busy = True
    h.clock.advance(3600)
    h.sync()
    assert old.identifier in h.adapter.items
    h.adapter.busy = False
    h.adapter.apply_filter(old.identifier)  # edited just now -> protected and not archived
    h.sync()
    assert old.identifier in h.adapter.items


def test_retention_keeps_collage_job_together(h):
    components, collage = h.adapter.capture_collage(4)
    h.adapter.capture_image()
    h.sync()
    h.clock.advance(3600)
    enable_retention(h)
    h.sync()
    assert all(c.identifier not in h.adapter.items for c in [*components, collage])


def test_retention_vetoed_when_gallery_lacks_file(h):
    old = h.adapter.capture_image()
    h.adapter.capture_image()
    h.sync()
    h.state.processed.pop((old.identifier, 0))
    h.clock.advance(3600)
    enable_retention(h)
    h.sync()
    assert old.identifier in h.adapter.items


def test_interrupted_retention_resumes(h):
    old = h.adapter.capture_image()
    h.adapter.capture_image()
    h.sync()
    h.store.add_deletion(operation_id="retention-x", origin="retention", scope="job", target=old.job_identifier, remote_status="not_applicable")
    h.adapter.ready = False  # app not started yet: nothing happens
    h.sync()
    assert old.identifier in h.adapter.items
    h.adapter.ready = True
    h.start(retention_enabled=True, retention_dry_run=False, retention_grace_hours=1000)  # only the interrupted op may remove it
    h.sync()
    assert old.identifier not in h.adapter.items
    assert h.store.get_deletion("retention-x")["local_status"] == "done"
    assert h.state.received_deletions == []


def test_pending_retention_is_not_resumed_while_disabled_or_dry_run(h):
    old = h.adapter.capture_image()
    h.adapter.capture_image()
    h.sync()
    h.store.add_deletion(operation_id="retention-x", origin="retention", scope="job", target=old.job_identifier, remote_status="not_applicable")
    h.start()  # retention disabled (default)
    h.sync()
    h.start(retention_enabled=True, retention_dry_run=True)
    h.sync()
    assert old.identifier in h.adapter.items
    assert h.store.get_deletion("retention-x")["local_status"] == "pending"


def test_retention_aborts_when_file_was_overwritten_but_not_committed(h):
    old = h.adapter.capture_image()
    h.adapter.capture_image()
    h.sync()
    old.processed.write_bytes(b"edit in progress")  # filter router writes before update_item commits
    h.clock.advance(3600)
    enable_retention(h)
    h.sync()
    assert old.identifier in h.adapter.items


def test_user_deletion_during_pending_retention_still_creates_tombstone(h):
    old = h.adapter.capture_image()
    h.adapter.capture_image()
    h.sync()
    h.store.add_deletion(operation_id="retention-x", origin="retention", scope="job", target=old.job_identifier, remote_status="not_applicable")
    h.adapter.app_delete(old.identifier)  # guest deletes it before retention resumed
    h.sync()
    assert [d["identifier"] for d in h.state.received_deletions] == [old.identifier]


def test_failing_local_deletion_does_not_block_uploads(h):
    item = h.adapter.capture_image()
    h.sync()
    h.state.delete_from_gallery("media", item.identifier)

    def broken(identifier):
        raise PermissionError("cache locked")

    h.adapter.cache_files_for = broken
    h.sync()
    other = h.adapter.capture_image()
    h.sync()
    assert any(u["identifier"] == other.identifier for u in h.state.uploads)
