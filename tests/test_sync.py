"""Upload, revision, QR-token and failure-handling acceptance tests (plan section 18)."""

from __future__ import annotations

import hashlib
import re

import pytest

from photoz_gallery_sync_plugin.core.tokens import hash_share_token


def processed_uploads(state, identifier):
    return sorted((u for u in state.uploads if u["identifier"] == identifier and u["file_role"] == "processed"), key=lambda u: u["revision"])


def test_single_photo_upload_includes_complete_metadata(h):
    item = h.adapter.capture_image()
    h.sync()

    meta = processed_uploads(h.state, item.identifier)[0]
    assert meta == {
        **meta,
        "device_id": "booth-1",
        "photobooth_version": "9.2.2",
        "identifier": item.identifier,
        "job_identifier": item.job_identifier,
        "revision": 0,
        "media_type": "image",
        "show_in_gallery": True,
        "captured_at": "2026-12-22T18:00:00Z",
        "capture_time_trusted": True,
        "file_role": "processed",
        "filename": item.processed.name,
        "content_type": "image/jpeg",
        "byte_size": item.processed.stat().st_size,
        "sha256": hashlib.sha256(item.processed.read_bytes()).hexdigest(),
    }
    originals = [u for u in h.state.uploads if u["file_role"] == "original"]
    assert len(originals) == 1 and originals[0]["identifier"] == item.identifier
    assert h.engine.stats()["pending_uploads"] == 0
    # snapshots are removed once archived
    assert not any((h.settings.state_dir / "snapshots").iterdir())


def test_visible_media_uploads_before_originals(h):
    item = h.adapter.capture_image()
    h.sync()
    roles = [u["file_role"] for u in h.state.uploads if u["identifier"] == item.identifier]
    assert roles == ["processed", "original"]


def test_collage_relationships_and_hidden_components(h):
    components, collage = h.adapter.capture_collage(4)
    h.sync()

    by_id = {u["identifier"]: u for u in h.state.uploads if u["file_role"] == "processed"}
    assert set(by_id) == {c.identifier for c in components} | {collage.identifier}
    assert {u["job_identifier"] for u in by_id.values()} == {collage.job_identifier}
    assert by_id[collage.identifier]["media_type"] == "collage"
    assert by_id[collage.identifier]["show_in_gallery"] is True
    assert by_id[collage.identifier]["component_index"] is None
    assert [by_id[c.identifier]["component_index"] for c in components] == [0, 1, 2, 3]
    assert all(by_id[c.identifier]["show_in_gallery"] is False for c in components)
    assert len([u for u in h.state.uploads if u["file_role"] == "original"]) == 4


def test_video_is_not_treated_as_jpeg(h):
    item = h.adapter.capture_video()
    h.sync()
    assert processed_uploads(h.state, item.identifier)[0]["content_type"] == "video/mp4"


def test_filter_revisions_are_preserved_and_originals_not_duplicated(h):
    item = h.adapter.capture_image()
    contents = [item.processed.read_bytes()]
    for _ in range(2):
        h.adapter.apply_filter(item.identifier)
        contents.append(item.processed.read_bytes())
    h.sync()

    revisions = processed_uploads(h.state, item.identifier)
    assert [u["revision"] for u in revisions] == [0, 1, 2]
    for rev, content in enumerate(contents):
        assert h.state.processed_content[(item.identifier, rev)] == content
    assert len([u for u in h.state.uploads if u["file_role"] == "original"]) == 1


def test_overlapping_edit_is_never_mislabeled(h):
    item = h.adapter.capture_image()
    h.sync()

    # A second edit commits while the first edit's hook is copying the file.
    def concurrent_edit(identifier):
        h.adapter.on_get_media = None
        h.adapter.apply_filter(identifier, fire_hook=False)

    h.adapter.apply_filter(item.identifier, fire_hook=False)
    h.adapter.on_get_media = concurrent_edit
    h.engine.on_files_updated([item.processed])  # hook for revision 1 arrives late
    h.engine.on_files_updated([item.processed])  # hook for revision 2
    h.sync()

    revisions = processed_uploads(h.state, item.identifier)
    assert [u["revision"] for u in revisions] == [0, 2]
    assert h.state.processed_content[(item.identifier, 2)] == item.processed.read_bytes()
    assert [(g["revision"], g["reason"]) for g in h.store.gaps()] == [(1, "overlapping_edit")]


def test_revisions_created_offline_upload_later(h):
    h.go_offline()
    item = h.adapter.capture_image()
    h.adapter.apply_filter(item.identifier)
    h.adapter.apply_filter(item.identifier)
    h.sync()
    assert h.state.uploads == []
    assert h.engine.stats()["paused"] == "gallery unreachable"

    h.go_online()
    h.sync()
    assert [u["revision"] for u in processed_uploads(h.state, item.identifier)] == [0, 1, 2]


def test_qr_link_generated_offline_is_stable_and_minimal(h):
    h.go_offline()
    item = h.adapter.capture_image()
    links = h.engine.share_links(item.identifier)
    assert len(links) == 1
    match = re.fullmatch(re.escape(h.settings.base_url) + r"/share/([A-Za-z0-9_-]{43,})", links[0])
    assert match, links[0]
    token = match.group(1)
    assert item.identifier not in links[0] and item.job_identifier not in links[0] and item.processed.name not in links[0]

    h.adapter.apply_filter(item.identifier)
    assert h.engine.share_links(item.identifier) == links

    h.start()  # application restart
    assert h.engine.share_links(item.identifier) == links

    h.go_online()
    h.sync()
    assert h.state.tokens[item.identifier] == hash_share_token(token)
    assert all(token not in str(u) for u in h.state.uploads)  # raw token never leaves the device


def test_token_created_after_upload_is_registered_later(h):
    h.adapter.engine = None  # hook missed: the item is found by reconciliation, so no token exists before its uploads
    item = h.adapter.capture_image()
    h.adapter.engine = h.engine
    h.sync()
    assert item.identifier not in h.state.tokens and h.engine.stats()["pending_uploads"] == 0
    uploads_before = len(h.state.uploads)

    token = h.engine.share_links(item.identifier)[0].rsplit("/", 1)[1]
    h.sync()
    assert h.state.tokens[item.identifier] == hash_share_token(token)
    assert h.store.get_token(item.identifier)["status"] == "registered"
    # carried by an exact retry of the archived processed file: nothing new is archived
    retry = h.state.uploads[uploads_before:]
    assert [(u["file_role"], u["revision"]) for u in retry] == [("processed", 0)]
    assert retry[0]["photo_share_token_hash"] == hash_share_token(token)
    assert ("PUT", f"/api/v1/media/{item.identifier}/share-token") not in h.state.requests


@pytest.mark.parametrize("media_type", ["collage", "animation", "multicamera"])
def test_collage_qr_token_is_registered_with_finished_collage_upload(h, media_type):
    components, collage = h.adapter.capture_collage(4, media_type=media_type)
    h.sync()  # the finished collage is archived before the kiosk asks for its QR code
    link = h.engine.share_links(collage.identifier)[0]  # photobooth-app presents the finished collage item
    token = link.rsplit("/", 1)[1]
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", token)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()

    job_uploads = [u for u in h.state.uploads if u["job_identifier"] == collage.job_identifier]
    carriers = [u for u in job_uploads if u.get("photo_share_token_hash") == token_hash]
    assert carriers and all(u["identifier"] == collage.identifier for u in carriers)
    assert carriers[0] == {**carriers[0], "media_type": media_type, "show_in_gallery": True, "file_role": "processed", "revision": 0}
    assert not any(u.get("photo_share_token_hash") for u in job_uploads if u["identifier"] != collage.identifier)
    assert h.state.tokens[collage.identifier] == token_hash
    assert h.store.get_token(collage.identifier)["status"] == "registered"

    h.sync()
    assert h.engine.share_links(collage.identifier) == [link]
    assert all(token not in str(u) for u in h.state.uploads)


def test_late_collage_token_is_registered_by_exact_retry_of_the_collage(h):
    h.adapter.engine = None  # hooks missed: reconciliation queues the job without tokens
    components, collage = h.adapter.capture_collage(4)
    h.adapter.engine = h.engine
    h.sync()
    assert h.engine.stats()["pending_uploads"] == 0 and not h.state.tokens

    token = h.engine.share_links(collage.identifier)[0].rsplit("/", 1)[1]
    h.sync()
    assert h.state.tokens == {collage.identifier: hash_share_token(token)}
    assert h.store.get_token(collage.identifier)["status"] == "registered"


def test_revoked_token_is_not_resurrected_by_retries(h):
    h.go_offline()
    item = h.adapter.capture_image()
    h.engine.share_links(item.identifier)
    h.state.revoke_token(item.identifier)
    h.go_online()
    h.sync()
    assert h.store.get_token(item.identifier)["status"] == "revoked"
    assert item.identifier not in h.state.tokens

    h.adapter.apply_filter(item.identifier)
    h.sync()
    latest = processed_uploads(h.state, item.identifier)[-1]
    assert latest["revision"] == 1 and "photo_share_token_hash" not in latest
    assert h.engine.share_links(item.identifier)  # QR still works offline; gallery decides access


def test_uploads_do_not_depend_on_event_precreation(h):
    assert h.state.events == {}
    item = h.adapter.capture_image()
    h.sync()
    media = h.store.get_media(item.identifier)
    assert media["event_id"] == "evt-2026-12-22"


def test_invalid_credentials_do_not_block_capture(h):
    h.state.token = "rotated"
    item = h.adapter.capture_image()  # hooks must not raise
    h.adapter.apply_filter(item.identifier)
    assert h.engine.share_links(item.identifier)
    h.sync()
    stats = h.engine.stats()
    assert stats["paused"] == "authentication failed"
    assert stats["pending_uploads"] == 3


def test_failed_uploads_retry_with_backoff(h):
    h.state.fail_next = 2
    item = h.adapter.capture_image()
    h.sync()
    assert h.engine.stats()["pending_uploads"] >= 1
    h.clock.advance(3600)
    h.sync(3)
    assert h.engine.stats()["pending_uploads"] == 0
    assert processed_uploads(h.state, item.identifier)


def test_lost_acknowledgment_retry_does_not_duplicate(h):
    h.state.store_then_fail_next = 1
    item = h.adapter.capture_image()
    h.sync()
    h.clock.advance(3600)
    h.sync()
    assert len(h.state.processed) == 1
    assert h.store.files_for(item.identifier)[0]["status"] == "archived"


def test_unverified_acknowledgment_is_not_archival(h):
    h.state.ack_override = {"sha256": "0" * 64}
    item = h.adapter.capture_image()
    h.sync()
    assert all(f["status"] == "pending" for f in h.store.files_for(item.identifier))
    h.state.ack_override = None
    h.clock.advance(3600)
    h.sync()
    assert all(f["status"] == "archived" for f in h.store.files_for(item.identifier))


def test_conflict_is_kept_not_overwritten(h):
    item = h.adapter.capture_image()
    h.state.processed[(item.identifier, 0)] = "f" * 64
    h.sync()
    processed = [f for f in h.store.files_for(item.identifier) if f["file_role"] == "processed"][0]
    assert processed["status"] == "conflict"
    assert processed["snapshot_path"]  # snapshot retained for investigation


def test_pending_operations_survive_restart(h):
    h.go_offline()
    item = h.adapter.capture_image()
    h.adapter.apply_filter(item.identifier)
    h.store.close()
    h.engine = None

    h.start()
    h.go_online()
    h.sync()
    assert [u["revision"] for u in processed_uploads(h.state, item.identifier)] == [0, 1]


def test_reconciliation_picks_up_media_missed_while_disabled(h):
    h.adapter.engine = None  # plugin disabled: hooks are not delivered
    item = h.adapter.capture_image()
    h.adapter.apply_filter(item.identifier)
    h.adapter.engine = h.engine
    h.sync()
    assert [u["revision"] for u in processed_uploads(h.state, item.identifier)] == [1]
    assert [g["revision"] for g in h.store.gaps()] == [0]  # never observed, recorded as a gap


def test_missing_processed_file_warns_once_and_recovers_when_restored(h, caplog):
    h.adapter.engine = None  # existing media from before the plugin was enabled
    item = h.adapter.capture_image()
    content = item.processed.read_bytes()
    item.processed.unlink()
    h.adapter.engine = h.engine

    with caplog.at_level("WARNING", logger="photoz_gallery_sync_plugin.core.engine"):
        h.sync(cycles=3)
    assert len([r for r in caplog.records if "processed file missing" in r.getMessage()]) == 1
    assert [(g["revision"], g["reason"]) for g in h.store.gaps()] == [(0, "file_missing")]
    assert processed_uploads(h.state, item.identifier) == []
    assert len([u for u in h.state.uploads if u["file_role"] == "original"]) == 1

    item.processed.write_bytes(content)
    h.sync()
    assert [u["revision"] for u in processed_uploads(h.state, item.identifier)] == [0]
    assert h.store.gaps() == []


def test_interrupted_snapshot_is_recovered(h):
    h.go_offline()
    item = h.adapter.capture_image()
    row = h.store.files_for(item.identifier)[0]
    final = h.settings.state_dir / "snapshots" / row["snapshot_path"].split("\\")[-1].split("/")[-1]
    final.rename(final.with_name(final.name + ".partial"))  # crash between DB insert and rename
    stray = h.settings.state_dir / "snapshots" / "deadbeef.jpg.partial"
    stray.write_bytes(b"incomplete")

    h.store.close()
    h.start()
    h.go_online()
    h.sync()
    assert final.exists() is False  # uploaded and removed
    assert not stray.exists()
    assert processed_uploads(h.state, item.identifier)


def test_capture_time_from_unsynchronized_clock_is_flagged_then_corrected(h):
    h.clock.trusted = False
    h.go_offline()
    item = h.adapter.capture_image()
    h.sync()

    h.clock.advance(600)
    h.clock.wall = h.clock.wall.replace(year=2027)  # NTP fixed the wall clock
    h.clock.trusted = True
    h.go_online()
    h.sync()
    meta = processed_uploads(h.state, item.identifier)[0]
    assert meta["capture_time_trusted"] is True
    assert meta["capture_time_source"] == "corrected_after_sync"
    assert meta["captured_at"].startswith("2027-")


def test_capture_time_stays_untrusted_after_reboot(h):
    h.clock.trusted = False
    h.go_offline()
    item = h.adapter.capture_image()
    h.clock.boot = "boot-2"
    h.clock.trusted = True
    h.go_online()
    h.sync()
    meta = processed_uploads(h.state, item.identifier)[0]
    assert meta["capture_time_trusted"] is False
    assert meta["capture_time_source"] == "device_clock_unsynchronized"


def test_worker_does_not_mark_snapshot_lost_while_hook_is_finalizing_it(h):
    import threading
    import time

    item = h.adapter.capture_image()
    snapshots_before = set((h.settings.state_dir / "snapshots").iterdir())
    h.adapter.apply_filter(item.identifier, fire_hook=False)
    finalize = threading.Event()
    real_commit = h.engine.snapshots.commit

    def slow_commit(pending):
        finalize.wait(5)
        real_commit(pending)

    h.engine.snapshots.commit = slow_commit
    hook = threading.Thread(target=h.engine.on_files_updated, args=([item.processed],))
    hook.start()
    while not any(p.name.endswith(".partial") for p in (h.settings.state_dir / "snapshots").iterdir()):
        time.sleep(0.01)
    time.sleep(0.05)  # hook now holds the snapshot lock with the row committed but the file not finalized
    threading.Timer(0.2, finalize.set).start()
    h.sync()
    hook.join()
    h.engine.snapshots.commit = real_commit
    h.sync()
    assert snapshots_before
    assert all(f["status"] == "archived" for f in h.store.files_for(item.identifier))
