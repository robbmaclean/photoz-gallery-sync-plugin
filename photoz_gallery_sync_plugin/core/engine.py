"""Synchronization engine: the version-independent business logic of the plugin.

Hook handlers (``on_files_*``, ``share_links``) run on photobooth-app threads. They only do local work
(database lookups, file snapshots, SQLite writes) and never touch the network or raise. All network
communication happens on one background worker thread.
"""

from __future__ import annotations

import logging
import random
import shutil
import sqlite3
import threading
import uuid
from collections.abc import Iterable
from datetime import timedelta
from pathlib import Path
from typing import Any

from ..adapters.photobooth_adapter import PhotoboothAdapter
from .api_client import ApiResult, GalleryClient, Outcome
from .clock import Clock
from .models import COMPOSITE_MEDIA_TYPES, MediaRecord
from .retention import RetentionPlan, plan_retention, recycle_files_safe_to_remove
from .settings import SyncSettings
from .snapshots import PendingSnapshot, SnapshotDir, sha256_file
from .store import ARCHIVED, CONFLICT, LOST, ORIGIN_KIOSK, ORIGIN_RETENTION, REJECTED, Store
from .tokens import hash_share_token, new_share_token
from .util import content_type_for, normalize_uuid, same_path, to_iso

logger = logging.getLogger(__name__)

PRIORITY_VISIBLE = 0
PRIORITY_HIDDEN = 10
PRIORITY_ORIGINAL = 20
RECENT_ACTIVITY_PROTECTION_S = 15 * 60
AUTH_PAUSE_S = 10 * 60
UNSUPPORTED_PAUSE_S = 60 * 60
MAX_BACKOFF_S = 15 * 60
MAX_NETWORK_PAUSE_S = 5 * 60
DELETION_PAGES_PER_CYCLE = 10
UPLOADS_PER_CYCLE = 25
UPLOAD_BUDGET_S = 180.0


def backoff_delay(attempts: int, base: float = 5.0, cap: float = MAX_BACKOFF_S) -> float:
    """Exponential backoff with jitter (50-100% of the nominal delay)."""
    nominal = min(cap, base * (2 ** min(attempts, 16)))
    return nominal * random.uniform(0.5, 1.0)


class SyncEngine:
    def __init__(
        self,
        settings: SyncSettings,
        adapter: PhotoboothAdapter,
        store: Store,
        client: GalleryClient,
        clock: Clock | None = None,
        plugin_version: str = "0",
    ) -> None:
        self.settings = settings
        self.adapter = adapter
        self.store = store
        self.client = client
        self.clock = clock or Clock()
        self.plugin_version = plugin_version
        self.snapshots = SnapshotDir(settings.state_dir / "snapshots")

        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._snapshot_lock = threading.RLock()
        self._plugin_deleting: set[str] = set()
        self._plugin_deleting_lock = threading.Lock()

        self._backoff: dict[str, float] = {}
        self._attempts: dict[str, int] = {}
        self._pause_until = 0.0
        self._pause_reason: str | None = None
        self._network_failures = 0
        self._last_periodic: float | None = None
        self._recovered = False
        self._job_activity: dict[str, float] = {}
        self.last_error: str | None = None
        self.last_success_at: str | None = None
        self.last_retention_plan: RetentionPlan | None = None
        self.unreferenced_snapshots = 0
        self.storage_alert: str | None = None

    # ================================================================ lifecycle
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="photoz-gallery-sync", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 15.0) -> bool:
        """Stop the worker. Returns False if it is still finishing a request (resources must stay open)."""
        self._stop.set()
        self._wake.set()
        thread = self._thread
        if thread:
            thread.join(timeout)
            if thread.is_alive():
                logger.warning("photoz-gallery-sync worker still finishing a request; it will exit afterwards")
                return False
        self._thread = None
        return True

    def wake(self) -> None:
        self._wake.set()

    def _run(self) -> None:
        logger.info("photoz-gallery-sync worker started")
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception as exc:  # the worker must never die
                self.last_error = f"worker error: {type(exc).__name__}: {exc}"
                logger.exception("photoz-gallery-sync worker cycle failed")
            self._wake.wait(timeout=self._seconds_until_next_cycle())
            self._wake.clear()
        logger.info("photoz-gallery-sync worker stopped")

    def _seconds_until_next_cycle(self) -> float:
        now = self.clock.monotonic()
        candidates = [self.settings.sync_interval_s]
        if self._last_periodic is not None:
            candidates.append(max(1.0, self._last_periodic + self.settings.sync_interval_s - now))
        candidates.extend(max(1.0, t - now) for t in self._backoff.values() if t > now)
        if self._pause_until > now:
            candidates.append(max(1.0, self._pause_until - now))
        return min(candidates)

    def run_once(self, *, force_periodic: bool = False) -> None:
        """One worker cycle. Public so tests can drive the engine deterministically."""
        if not self._recovered:
            self._recover_startup()
        now = self.clock.monotonic()
        periodic = force_periodic or self._last_periodic is None or now - self._last_periodic >= self.settings.sync_interval_s
        app_ready = self.adapter.is_ready()

        if app_ready and periodic:
            self.reconcile()
        if app_ready:
            self._process_local_deletions()
        if self._network_allowed():
            self._push_deletions()
            self._upload_pending()
            self._register_tokens()
            if periodic:
                self._pull_deletions()
        if app_ready:
            self._process_local_deletions()  # apply deletions learned from the gallery in this cycle
        if app_ready and periodic and self.settings.retention_enabled:
            self._run_retention()
        if periodic:
            self._last_periodic = now

    # ================================================================ hooks (app threads, local only, never raise)
    def on_files_added(self, files: Iterable[Path]) -> None:
        for path in files:
            self._guard(self._ingest_path, Path(path))
        self.wake()

    def on_files_updated(self, files: Iterable[Path]) -> None:
        for path in files:
            self._guard(self._ingest_path, Path(path))
        self.wake()

    def on_files_deleted(self, files: Iterable[Path]) -> None:
        for path in files:
            self._guard(self._handle_local_delete, Path(path))
        self.wake()

    def share_links(self, identifier: Any) -> list[str]:
        try:
            row = self._ensure_token(normalize_uuid(identifier))
            self.wake()
            return [self.settings.share_url(row["token"])]
        except Exception:
            logger.exception("could not create share link")
            return []

    def _ensure_token(self, identifier: str) -> sqlite3.Row:
        return self.store.get_or_create_token(
            identifier, new_share_token, hash_share_token, created_at=to_iso(self.clock.now()), clock_trusted=self.clock.is_trusted()
        )

    def _guard(self, fn, *args, **kwargs) -> None:
        try:
            fn(*args, **kwargs)
        except Exception as exc:
            self.last_error = f"{fn.__name__}: {type(exc).__name__}: {exc}"
            logger.exception("photoz-gallery-sync hook handler failed")

    # ================================================================ ingest & snapshots
    def _ingest_path(self, path: Path) -> None:
        record = self.adapter.find_media_by_path(path)
        if record is None:
            logger.warning(f"no media item found for {path}; it will be picked up by reconciliation if it exists")
            return
        self._ingest(record, path=path, live=True)

    def _ingest(self, record: MediaRecord, *, path: Path | None, live: bool) -> None:
        if self.store.is_tombstoned(record.identifier, record.job_identifier):
            return
        if live:
            self._job_activity[record.job_identifier] = self.clock.monotonic()
        self._remember(record, live=live)
        if live and record.show_in_gallery:
            # Persist the QR token before the first upload is queued: the kiosk asks for the share link only after
            # the item is presented, and a collage has no camera original whose later upload could carry the hash.
            self._ensure_token(record.identifier)
        if path is None or same_path(path, record.processed):
            self._snapshot_processed(record)
        if record.captured_original is not None and (path is None or same_path(path, record.captured_original)):
            self._snapshot_original(record)

    def _remember(self, record: MediaRecord, *, live: bool) -> None:
        existing = self.store.get_media(record.identifier)
        component_index = None
        if existing is None and not record.is_composite:
            captures = [m for m in self.adapter.get_job_media(record.job_identifier) if not m.is_composite]
            ids = [m.identifier for m in sorted(captures, key=lambda m: m.sequence)]
            component_index = ids.index(record.identifier) if record.identifier in ids else None
        if live:
            source = "device_clock_synchronized" if self.clock.is_trusted() else "device_clock_unsynchronized"
        else:
            source = "unknown"
        self.store.upsert_media(
            record,
            component_index=component_index,
            capture_time_source=source,
            boot_id=self.clock.boot_id(),
            seen_monotonic=self.clock.monotonic(),
        )

    def _snapshot_processed(self, record: MediaRecord) -> None:
        with self._snapshot_lock:
            if self.store.has_processed_revision(record.identifier, record.revision):
                return
            latest = self.store.latest_processed_revision(record.identifier)
            if latest is not None and record.revision < latest:
                return
            if not record.processed.is_file():
                # Reconciliation retries every cycle (the file may be restored); warn only on first detection.
                if self.store.record_gap(record.identifier, record.revision, "file_missing"):
                    logger.warning(f"processed file missing for {record.identifier} revision {record.revision}: {record.processed}")
                else:
                    logger.debug(f"processed file still missing for {record.identifier} revision {record.revision}")
                return
            pending = self.snapshots.prepare(record.processed, link=False)
            # If the revision changed while copying, the content may belong to a newer edit: never mislabel it.
            current = self.adapter.get_media(record.identifier)
            if current is None or current.revision != record.revision:
                self.snapshots.discard(pending)
                self.store.record_gap(record.identifier, record.revision, "overlapping_edit")
                logger.warning(f"revision {record.revision} of {record.identifier} changed during snapshot; not preserved")
                return
            gaps = range((latest + 1) if latest is not None else 0, record.revision)
            try:
                self.store.add_file(
                    identifier=record.identifier,
                    file_role="processed",
                    revision=record.revision,
                    sha256=pending.sha256,
                    byte_size=pending.byte_size,
                    filename=record.processed.name,
                    content_type=content_type_for(record.processed),
                    snapshot_path=str(pending.final_path),
                    priority=PRIORITY_VISIBLE if record.show_in_gallery else PRIORITY_HIDDEN,
                    gaps=gaps,
                )
            except sqlite3.IntegrityError:
                self.snapshots.discard(pending)
                return
            self.snapshots.commit(pending)

    def _snapshot_original(self, record: MediaRecord) -> None:
        original = record.captured_original
        assert original is not None
        with self._snapshot_lock:
            # v9 never rewrites camera originals, so one archived copy per media item is sufficient
            if self.store.has_original(record.identifier) or not original.is_file():
                return
            pending = self.snapshots.prepare(original, link=True)
            try:
                self.store.add_file(
                    identifier=record.identifier,
                    file_role="original",
                    revision=record.revision,
                    sha256=pending.sha256,
                    byte_size=pending.byte_size,
                    filename=original.name,
                    content_type=content_type_for(original),
                    snapshot_path=str(pending.final_path),
                    priority=PRIORITY_ORIGINAL,
                )
            except sqlite3.IntegrityError:
                self.snapshots.discard(pending)
                return
            self.snapshots.commit(pending)

    # ================================================================ local deletion detection
    def _handle_local_delete(self, path: Path) -> None:
        row = self.store.media_by_processed_path(str(path))
        if row is None:
            logger.warning(f"deleted file {path} is unknown to photoz-gallery-sync; nothing to propagate")
            return
        identifier, job = row["identifier"], row["job_identifier"]
        with self._plugin_deleting_lock:
            if identifier in self._plugin_deleting:
                return  # emitted by the plugin's own application-aware deletion
        if row["media_type"] in COMPOSITE_MEDIA_TYPES:
            scope, target = "job", job
        else:
            scope, target = "media", identifier
        self.store.add_deletion(operation_id=str(uuid.uuid4()), origin=ORIGIN_KIOSK, scope=scope, target=target, remote_status="pending")
        self._cancel_scope(scope, target)
        self.store.set_media_state(identifier, "deleted")
        logger.info(f"recorded kiosk deletion of {scope} {target}")

    def _cancel_scope(self, scope: str, target: str) -> None:
        for snapshot in self.store.cancel_files(self.store.identifiers_in_scope(scope, target)):
            self.snapshots.remove(snapshot)

    # ================================================================ reconciliation
    def _recover_startup(self) -> None:
        with self._snapshot_lock:  # hooks may be creating snapshots right now
            finished, removed = self.snapshots.recover(self.store.referenced_snapshot_paths())
            self.unreferenced_snapshots = len(self.snapshots.unreferenced(self.store.referenced_snapshot_paths()))
        if finished or removed:
            logger.info(f"snapshot recovery: finished {finished}, removed {removed} incomplete files")
        requeued = self.store.requeue_rejected()
        if requeued:
            logger.info(f"retrying {requeued} previously rejected uploads")
        if self.unreferenced_snapshots:
            logger.warning(f"{self.unreferenced_snapshots} unreferenced snapshot files kept for manual review")
        self._recovered = True

    def reconcile(self) -> None:
        """Discover media or revisions that were not queued (plugin disabled, crash, missed hook)."""
        app_ids: set[str] = set()
        for record in self.adapter.list_all_media():
            app_ids.add(record.identifier)
            tombstones = self.store.tombstones_covering(record.identifier, record.job_identifier)
            if tombstones:
                # e.g. restored from an old backup: re-apply the intentional deletion locally
                for op in tombstones:
                    if op["local_status"] != "pending":
                        self.store.set_deletion_status(op["operation_id"], local="pending")
                continue
            existing = self.store.get_media(record.identifier)
            needs_processed = existing is None or existing["latest_revision"] is None or existing["latest_revision"] < record.revision
            needs_original = record.captured_original is not None and not self.store.has_original(record.identifier)
            if existing is None or existing["local_state"] != "present" or needs_processed or needs_original:
                self._guard(self._ingest, record, path=None, live=False)
        missing = [r["identifier"] for r in self.store.present_media() if r["identifier"] not in app_ids]
        if missing:
            # Not proof of intentional deletion (bulk clear, crash during delete): local-only, uploads continue.
            self.store.mark_media_missing(missing)
            logger.info(f"{len(missing)} media items no longer present locally; treated as local-only removal")

    # ================================================================ network helpers
    def _network_allowed(self) -> bool:
        return self.clock.monotonic() >= self._pause_until

    def _pause(self, reason: str, seconds: float) -> None:
        self._pause_until = self.clock.monotonic() + seconds
        self._pause_reason = reason

    def _in_backoff(self, key: str) -> bool:
        until = self._backoff.get(key)
        return until is not None and self.clock.monotonic() < until

    def _schedule_retry(self, key: str, attempts: int, retry_after: float | None = None) -> None:
        delay = max(retry_after or 0.0, backoff_delay(attempts))
        self._backoff[key] = self.clock.monotonic() + delay

    def _handle_common_failure(self, result: ApiResult, what: str) -> bool:
        """Handle failures that affect all requests. Returns True when the caller should stop this cycle."""
        self.last_error = f"{what}: {result.error_code or result.outcome.value}: {result.message}"
        if result.outcome is Outcome.AUTH:
            logger.error(f"gallery rejected device credentials ({result.status_code}); pausing synchronization")
            self._pause("authentication failed", AUTH_PAUSE_S)
            return True
        if result.outcome is Outcome.UNSUPPORTED:
            logger.error(f"gallery reports unsupported client/version: {result.message}")
            self._pause("unsupported version", UNSUPPORTED_PAUSE_S)
            return True
        if result.outcome is Outcome.RETRY and result.status_code is None:
            self._network_failures += 1
            self._pause("gallery unreachable", min(MAX_NETWORK_PAUSE_S, backoff_delay(self._network_failures, base=2.0)))
            return True
        return False

    def _network_success(self) -> None:
        self._network_failures = 0
        self._pause_reason = None
        self.last_success_at = to_iso(self.clock.now())

    # ================================================================ uploads
    def _next_upload(self) -> sqlite3.Row | None:
        for row in self.store.pending_files():
            if not self._in_backoff(f"file:{row['id']}"):
                return row
        return None

    def _upload_pending(self) -> None:
        # bounded per cycle so deletion sync is not starved while captures keep arriving
        deadline = self.clock.monotonic() + UPLOAD_BUDGET_S
        for _ in range(UPLOADS_PER_CYCLE):
            if self._stop.is_set() or not self._network_allowed() or self.clock.monotonic() > deadline:
                return
            row = self._next_upload()
            if row is None:
                return
            if self._upload_one(row):
                return
        self.wake()  # more work remains: continue right after the rest of this cycle

    def _upload_one(self, row: sqlite3.Row) -> bool:
        """Upload one queued file. Returns True if the cycle should stop (global failure)."""
        media = self.store.get_media(row["identifier"])
        if media is None:
            self.store.file_failed(row["id"], "media metadata missing", status=LOST)
            return False
        if self.store.is_tombstoned(media["identifier"], media["job_identifier"]):
            self._cancel_scope("media", media["identifier"])
            return False
        snapshot = Path(row["snapshot_path"]) if row["snapshot_path"] else None
        if snapshot is None or not snapshot.is_file():
            with self._snapshot_lock:  # a hook may be between recording the row and finalizing the file
                current = self.store.get_file(row["id"])
                if current is None or current["status"] != "pending":
                    return False  # cancelled concurrently by a deletion
                if snapshot is not None and snapshot.is_file():
                    return False  # finalized meanwhile; picked up again by the upload loop
                logger.error(f"snapshot missing for {row['identifier']} {row['file_role']} r{row['revision']}")
                self.store.file_failed(row["id"], "snapshot file missing", status=LOST)
            return False
        if sha256_file(snapshot) != row["sha256"]:
            logger.error(f"snapshot corrupted for {row['identifier']} {row['file_role']} r{row['revision']}")
            self.store.file_failed(row["id"], "snapshot content does not match recorded hash", status=LOST)
            return False

        token = self.store.get_token(media["identifier"])
        metadata = self._metadata(row, media, token)
        result = self.client.upload_media(metadata, snapshot)
        key = f"file:{row['id']}"

        if result.ok:
            if not self._ack_matches(result.body, row):
                self.store.file_failed(row["id"], "archival acknowledgment did not match uploaded file")
                self._schedule_retry(key, row["attempts"] + 1)
                return False
            self._network_success()
            self.store.mark_archived(row["id"], archived_at=to_iso(self.clock.now()), clock_trusted=self.clock.is_trusted())
            self.snapshots.remove(snapshot)
            if isinstance(result.body.get("event"), dict):
                self.store.set_media_event(media["identifier"], result.body["event"])
            if "photo_share_token_hash" in metadata:
                self._apply_token_status(media, result.body)
            return False
        if result.outcome is Outcome.CONFLICT:
            logger.error(f"gallery reports immutable conflict for {row['identifier']} {row['file_role']} r{row['revision']}")
            self.store.file_failed(row["id"], f"conflict: {result.message}", status=CONFLICT)
            return False
        if result.outcome is Outcome.DELETED:
            self._apply_gallery_tombstone(result.body, media["identifier"])
            return False
        if result.outcome is Outcome.REJECTED:
            logger.error(f"gallery rejected upload {row['identifier']} {row['file_role']}: {result.message}")
            self.store.file_failed(row["id"], f"rejected: {result.error_code}: {result.message}", status=REJECTED)
            return False
        if self._handle_common_failure(result, "upload"):
            return True
        self.store.file_failed(row["id"], f"{result.error_code or result.status_code}: {result.message}")
        self._schedule_retry(key, row["attempts"] + 1, result.retry_after)
        return False

    @staticmethod
    def _ack_matches(body: dict[str, Any], row: sqlite3.Row) -> bool:
        try:
            same_id = normalize_uuid(str(body.get("identifier"))) == row["identifier"]
        except ValueError:
            return False
        return (
            body.get("status") == "archived"
            and same_id
            and body.get("file_role") == row["file_role"]
            and str(body.get("sha256", "")).lower() == row["sha256"]
            and (row["file_role"] != "processed" or body.get("revision") == row["revision"])
        )

    def _capture_time(self, media: sqlite3.Row) -> tuple[str | None, bool, str]:
        source = media["capture_time_source"] or "unknown"
        if media["capture_time_trusted"]:
            return media["captured_at"], True, source
        if (
            source == "device_clock_unsynchronized"
            and media["seen_monotonic"] is not None
            and media["boot_id"] == self.clock.boot_id()
            and self.clock.is_trusted()
        ):
            elapsed = self.clock.monotonic() - float(media["seen_monotonic"])
            corrected = to_iso(self.clock.now() - timedelta(seconds=max(0.0, elapsed)))
            self.store.correct_capture_time(media["identifier"], corrected)
            return corrected, True, "corrected_after_sync"
        return media["captured_at"], False, source

    def _metadata(self, row: sqlite3.Row, media: sqlite3.Row, token: sqlite3.Row | None) -> dict[str, Any]:
        captured_at, trusted, source = self._capture_time(media)
        metadata: dict[str, Any] = {
            "device_id": self.settings.device_id,
            "photobooth_version": self.adapter.photobooth_version,
            "plugin_version": self.plugin_version,
            "identifier": media["identifier"],
            "job_identifier": media["job_identifier"],
            "revision": row["revision"],
            "media_type": media["media_type"],
            "show_in_gallery": bool(media["show_in_gallery"]),
            "captured_at": captured_at,
            "capture_time_trusted": trusted,
            "capture_time_source": source,
            "component_index": media["component_index"],
            "file_role": row["file_role"],
            "filename": row["filename"],
            "content_type": row["content_type"],
            "byte_size": row["byte_size"],
            "sha256": row["sha256"],
        }
        if token is not None and token["status"] == "unregistered":
            metadata["photo_share_token_hash"] = token["token_hash"]
            metadata["token_created_at"] = token["created_at"]
            metadata["token_created_at_trusted"] = bool(token["created_clock_trusted"])
        return metadata

    # ================================================================ share token registration
    def _apply_token_status(self, media: sqlite3.Row, body: dict[str, Any]) -> str | None:
        """Record ``share_token.status`` of an acknowledgment for an upload that carried the token hash."""
        info = body.get("share_token")
        status = info.get("status") if isinstance(info, dict) else None
        if status in ("registered", "revoked", "rejected"):
            self.store.set_token_status(media["identifier"], status)
        log = logger.info if status == "registered" else logger.warning
        log(f"share token of {media['media_type']} {media['identifier']} (job {media['job_identifier']}): {status or 'no status acknowledged'}")
        return status

    def _token_carrier(self, media: sqlite3.Row) -> tuple[sqlite3.Row, PendingSnapshot] | None:
        """A fresh copy of an already archived file of ``media`` whose content still matches the archive."""
        archived = [f for f in self.store.files_for(media["identifier"]) if f["status"] == "archived"]
        archived.sort(key=lambda f: (f["file_role"] != "processed", -f["revision"]))
        for row in archived:
            source = media["processed_path"] if row["file_role"] == "processed" else media["original_path"]
            if not source or not Path(source).is_file():
                continue
            pending = self.snapshots.prepare(Path(source), link=False)
            if pending.sha256 == row["sha256"] and pending.byte_size == row["byte_size"]:
                return row, pending
            self.snapshots.discard(pending)  # edited since (that revision's own upload carries the hash)
        return None

    def _register_tokens(self) -> None:
        """Register tokens created after every file of their item was archived.

        The API has no separate registration request: the hash travels with an upload. An exact retry of an archived
        file is acknowledged as a duplicate (nothing changes in the archive) and registers the hash.
        """
        for token in self.store.tokens_awaiting_registration():
            if self._stop.is_set() or not self._network_allowed():
                return
            key = f"token:{token['identifier']}"
            if self._in_backoff(key):
                continue
            attempts = self._attempts.get(key, 0) + 1
            self._attempts[key] = attempts
            media = self.store.get_media(token["identifier"])
            if media is None or self.store.is_tombstoned(media["identifier"], media["job_identifier"]):
                continue
            carrier = self._token_carrier(media)
            if carrier is None:
                self.store.set_token_status(media["identifier"], "unregistered", "no unchanged local copy of an archived file to carry the token")
                self._schedule_retry(key, attempts)
                continue
            row, pending = carrier
            try:
                result = self.client.upload_media(self._metadata(row, media, token), pending.partial_path)
            finally:
                self.snapshots.discard(pending)
            if result.ok and self._ack_matches(result.body, row):
                self._network_success()
                if self._apply_token_status(media, result.body) not in ("registered", "revoked", "rejected"):
                    self._schedule_retry(key, attempts)
            elif result.outcome is Outcome.DELETED:
                self._apply_gallery_tombstone(result.body, media["identifier"])
            elif self._handle_common_failure(result, "share token registration"):
                return
            else:
                self.store.set_token_status(media["identifier"], "unregistered", f"{result.error_code or result.status_code}: {result.message}")
                self._schedule_retry(key, attempts, result.retry_after)

    # ================================================================ deletions
    def _apply_gallery_tombstone(self, body: dict[str, Any], identifier: str) -> None:
        info = body.get("deletion") if isinstance(body.get("deletion"), dict) else {}
        scope = info.get("scope") if info.get("scope") in ("media", "job") else "media"
        try:
            target = normalize_uuid(info.get("target_identifier") or identifier)
        except ValueError:
            target = identifier
        operation_id = str(info.get("operation_id") or f"gallery-410-{target}")
        self.store.add_deletion(operation_id=operation_id, origin="gallery", scope=scope, target=target, remote_status="not_applicable")
        self._cancel_scope(scope, target)
        logger.info(f"gallery reports {scope} {target} as deleted; applying locally")

    def _push_deletions(self) -> None:
        for op in self.store.deletions_pending_remote():
            if self._stop.is_set() or not self._network_allowed():
                return
            key = f"del-remote:{op['operation_id']}"
            if self._in_backoff(key):
                continue
            result = self.client.post_deletion(op["operation_id"], op["scope"], op["target_identifier"])
            if (result.ok and result.body.get("status") == "tombstoned") or result.outcome is Outcome.DELETED:
                self._network_success()
                self.store.set_deletion_status(op["operation_id"], remote="acked")
            elif result.outcome is Outcome.REJECTED:
                logger.error(f"gallery rejected deletion {op['operation_id']}: {result.message}")
                self.store.set_deletion_status(op["operation_id"], remote="rejected", error=result.message)
            elif self._handle_common_failure(result, "deletion"):
                return
            else:
                self.store.set_deletion_status(op["operation_id"], error=result.message or "unverified response")
                self._schedule_retry(key, op["attempts"] + 1, result.retry_after)

    def _pull_deletions(self) -> None:
        cursor = self.store.get_meta("deletion_cursor")
        for _ in range(DELETION_PAGES_PER_CYCLE):
            if self._stop.is_set():
                return
            result = self.client.get_deletions(cursor)
            if not result.ok:
                self._handle_common_failure(result, "deletion feed")
                return
            self._network_success()
            records = []
            for item in result.body.get("deletions") or []:
                try:
                    scope = item["scope"]
                    if scope not in ("media", "job"):
                        raise ValueError(scope)
                    records.append(
                        {"operation_id": str(item["operation_id"]), "scope": scope, "target_identifier": normalize_uuid(item["target_identifier"])}
                    )
                except (KeyError, TypeError, ValueError):
                    logger.warning("ignoring malformed deletion record from gallery")
            next_cursor = result.body.get("next_cursor")
            for rec in self.store.apply_remote_deletions(records, next_cursor):
                self._cancel_scope(rec["scope"], rec["target_identifier"])
                logger.info(f"gallery deleted {rec['scope']} {rec['target_identifier']}")
            if not result.body.get("has_more") or not next_cursor or next_cursor == cursor:
                return
            cursor = next_cursor

    def _process_local_deletions(self) -> None:
        for op in self.store.deletions_pending_local():
            if self._stop.is_set():
                return
            key = f"del-local:{op['operation_id']}"
            if self._in_backoff(key):
                continue
            if op["origin"] == ORIGIN_RETENTION and not self._retention_may_run(op["target_identifier"]):
                continue  # resumes when retention is enabled again and the job is not protected
            try:
                self._process_local_deletion(op)
            except Exception as exc:  # one broken operation must not block synchronization
                logger.exception(f"local deletion {op['operation_id']} failed")
                self.store.set_deletion_status(op["operation_id"], error=f"{type(exc).__name__}: {exc}")
                self._schedule_retry(key, op["attempts"] + 1)

    def _retention_may_run(self, job_identifier: str) -> bool:
        return (
            self.settings.retention_enabled
            and not self.settings.retention_dry_run
            and not self.adapter.is_processing_active()
            and job_identifier not in self._protected_jobs()
        )

    def _process_local_deletion(self, op: sqlite3.Row) -> None:
        scope, target, origin = op["scope"], op["target_identifier"], op["origin"]
        identifiers = set(self.store.identifiers_in_scope(scope, target))
        if scope == "job":
            identifiers |= {m.identifier for m in self.adapter.get_job_media(target)}
        records = {i: self.adapter.get_media(i) for i in sorted(identifiers)}
        if origin == ORIGIN_RETENTION:
            changed = [i for i, r in records.items() if r is not None and not self._still_archived(r)]
            if changed:
                logger.warning(f"retention of job {target} aborted: {changed} changed since archival")
                self.store.set_deletion_status(op["operation_id"], local="aborted")
                return
        failure = None
        for identifier, record in records.items():
            cache_files = self.adapter.cache_files_for(identifier)
            if record is not None:
                if origin == ORIGIN_RETENTION and not self._still_archived(record):
                    # an edit landed between the pre-check and now: keep everything that is left
                    logger.warning(f"retention of job {target} aborted: {identifier} was just edited")
                    self.store.set_deletion_status(op["operation_id"], local="aborted")
                    return
                with self._plugin_deleting_lock:
                    self._plugin_deleting.add(identifier)
                try:
                    self.adapter.delete_media(identifier)
                except Exception as exc:
                    logger.warning(f"application deletion of {identifier} raised {type(exc).__name__}: {exc}")
                finally:
                    with self._plugin_deleting_lock:
                        self._plugin_deleting.discard(identifier)
                if self.adapter.get_media(identifier) is not None:
                    failure = f"could not delete {identifier}"
                    continue
            for cache_file in cache_files:
                try:
                    Path(cache_file).unlink(missing_ok=True)
                except OSError as exc:
                    logger.warning(f"could not remove cache file {cache_file}: {exc}")
            if origin != ORIGIN_RETENTION:
                self._cancel_scope("media", identifier)
            self.store.set_media_state(identifier, "deleted")
        if failure:
            self.store.set_deletion_status(op["operation_id"], error=failure)
            self._schedule_retry(f"del-local:{op['operation_id']}", op["attempts"] + 1)
        else:
            self.store.set_deletion_status(op["operation_id"], local="done")
            if origin == ORIGIN_RETENTION:
                self._sweep_recycle()

    def _still_archived(self, record: MediaRecord) -> bool:
        """The current local content of ``record`` is exactly what the gallery acknowledged."""
        files = self.store.files_for(record.identifier)
        archived = {f["sha256"] for f in files if f["file_role"] == "processed" and f["revision"] == record.revision and f["status"] == ARCHIVED}
        if not archived:
            return False
        if record.captured_original is not None and not any(f["file_role"] == "original" and f["status"] == ARCHIVED for f in files):
            return False
        try:
            # catches an edit that already overwrote the file but has not committed its new revision yet
            return sha256_file(record.processed) in archived
        except OSError:
            return False

    # ================================================================ retention
    def _protected_jobs(self) -> set[str]:
        now = self.clock.monotonic()
        return {job for job, ts in self._job_activity.items() if now - ts < RECENT_ACTIVITY_PROTECTION_S}

    def _run_retention(self) -> None:
        plan = plan_retention(self.store, self.adapter, self.clock, self.settings, self._protected_jobs())
        self.last_retention_plan = plan
        self.storage_alert = None
        if plan.skipped_reason:
            return
        if plan.under_pressure and not plan.candidates:
            self.storage_alert = "free space below threshold and no archived media is eligible for removal"
            logger.error(f"photoz-gallery-sync: {self.storage_alert}")
        dry = self.settings.retention_dry_run
        for candidate in plan.candidates:
            if self._stop.is_set():
                return
            if not candidate.grace_elapsed and self._free_bytes() >= plan.threshold_bytes:
                continue
            reason = "grace period elapsed" if candidate.grace_elapsed else "low disk space"
            if dry:
                logger.info(f"[retention dry-run] would remove job {candidate.job_identifier} ({len(candidate.identifiers)} items, {reason})")
                continue
            if not self._remote_confirms(candidate.identifiers):
                continue
            operation_id = f"retention-{uuid.uuid4()}"
            self.store.add_deletion(
                operation_id=operation_id, origin=ORIGIN_RETENTION, scope="job", target=candidate.job_identifier, remote_status="not_applicable"
            )
            logger.info(f"retention: removing local job {candidate.job_identifier} ({reason})")
            op = self.store.get_deletion(operation_id)
            assert op is not None
            self._process_local_deletion(op)
        if not dry:
            self._sweep_recycle()

    def _free_bytes(self) -> int:
        return shutil.disk_usage(self.adapter.media_dir()).free

    def _remote_confirms(self, identifiers: list[str]) -> bool:
        """Best-effort second check with the gallery. Only a definite mismatch vetoes removal."""
        if not self._network_allowed():
            return True
        for identifier in identifiers:
            result = self.client.get_media(identifier)
            if result.outcome is Outcome.REJECTED:
                logger.error(f"retention veto: gallery does not know {identifier}")
                return False
            if not result.ok:
                return True  # offline/auth: rely on the durable archival acknowledgment
            remote = {(f.get("file_role"), f.get("sha256")) for f in result.body.get("files") or [] if isinstance(f, dict)}
            for f in self.store.files_for(identifier):
                if f["status"] == ARCHIVED and (f["file_role"], f["sha256"]) not in remote:
                    logger.error(f"retention veto: gallery is missing {f['file_role']} r{f['revision']} of {identifier}")
                    return False
        return True

    def _sweep_recycle(self) -> None:
        if not self.settings.retention_enabled or self.settings.retention_dry_run:
            return
        for path in recycle_files_safe_to_remove(self.store, self.adapter.recycle_dir()):
            path.unlink(missing_ok=True)

    # ================================================================ stats
    def stats(self) -> dict[str, Any]:
        counts = self.store.counts()
        plan = self.last_retention_plan
        return {
            "pending_uploads": counts.get("files_pending", 0),
            "archived_files": counts.get("files_archived", 0),
            "conflicts": counts.get("files_conflict", 0),
            "rejected": counts.get("files_rejected", 0),
            "lost": counts.get("files_lost", 0),
            "deletions_pending_remote": counts["deletions_pending_remote"],
            "deletions_pending_local": counts["deletions_pending_local"],
            "revision_gaps": counts["revision_gaps"],
            "tokens_unregistered": counts["tokens_unregistered"],
            "unreferenced_snapshots": self.unreferenced_snapshots,
            "paused": self._pause_reason if not self._network_allowed() else None,
            "last_success_at": self.last_success_at,
            "last_error": self.last_error,
            "retention": "disabled" if not self.settings.retention_enabled else ("dry-run" if self.settings.retention_dry_run else "enabled"),
            "free_gib": round(plan.free_bytes / 1024**3, 1) if plan else None,
            "storage_alert": self.storage_alert,
        }
