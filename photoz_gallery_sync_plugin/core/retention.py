"""Automatic local retention planning.

The gallery is the permanent archive; the Pi is temporary storage. A capture job becomes eligible for local
removal only when every file of every item in the job has a verified archival acknowledgment, no newer
revision exists locally, and the job is not protected (active, recent or most recent).
Retention is disabled and in dry-run mode by default.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from ..adapters.photobooth_adapter import PhotoboothAdapter
from .clock import Clock
from .settings import SyncSettings
from .store import ARCHIVED, BLOCKING_FILE_STATUSES, Store
from .util import parse_iso

GIB = 1024**3


@dataclass
class JobCandidate:
    job_identifier: str
    identifiers: list[str]
    last_archive_seq: int
    grace_elapsed: bool


@dataclass
class RetentionPlan:
    free_bytes: int
    total_bytes: int
    threshold_bytes: int
    candidates: list[JobCandidate] = field(default_factory=list)
    skipped_reason: str | None = None

    @property
    def under_pressure(self) -> bool:
        return self.free_bytes < self.threshold_bytes


def free_space_threshold(total_bytes: int, settings: SyncSettings) -> int:
    return int(max(settings.min_free_space_gib * GIB, total_bytes * settings.min_free_space_percent / 100.0))


def plan_retention(store: Store, adapter: PhotoboothAdapter, clock: Clock, settings: SyncSettings, protected_jobs: set[str]) -> RetentionPlan:
    usage = shutil.disk_usage(adapter.media_dir())
    plan = RetentionPlan(usage.free, usage.total, free_space_threshold(usage.total, settings))

    if adapter.is_processing_active():
        plan.skipped_reason = "capture job in progress"
        return plan

    app_media = list(adapter.list_all_media())
    app_by_id = {m.identifier: m for m in app_media}
    if app_media:
        protected_jobs = protected_jobs | {app_media[-1].job_identifier}  # most recent job may be on screen

    jobs: dict[str, list] = {}
    for row in store.present_media():
        jobs.setdefault(row["job_identifier"], []).append(row)

    now = clock.now()
    clock_trusted = clock.is_trusted()
    grace = timedelta(hours=settings.retention_grace_hours)

    for job_id, rows in jobs.items():
        if job_id in protected_jobs:
            continue
        # every app item of the job must be known to the plugin (otherwise something is not queued yet)
        app_job_ids = {m.identifier for m in app_media if m.job_identifier == job_id}
        if not app_job_ids.issubset({r["identifier"] for r in rows}):
            continue
        eligible = True
        max_seq = 0
        latest_archived_at = None
        all_trusted = True
        for row in rows:
            identifier = row["identifier"]
            app_item = app_by_id.get(identifier)
            if app_item is None or row["latest_revision"] is None or app_item.revision != row["latest_revision"]:
                eligible = False
                break
            files = store.files_for(identifier)
            if any(f["status"] in BLOCKING_FILE_STATUSES for f in files):
                eligible = False
                break
            archived = [f for f in files if f["status"] == ARCHIVED]
            if not any(f["file_role"] == "processed" and f["revision"] == row["latest_revision"] for f in archived):
                eligible = False
                break
            if app_item.captured_original is not None and not any(f["file_role"] == "original" for f in archived):
                eligible = False
                break
            for f in archived:
                max_seq = max(max_seq, f["archive_seq"] or 0)
                all_trusted = all_trusted and bool(f["archived_clock_trusted"])
                ts = parse_iso(f["archived_at"])
                latest_archived_at = ts if latest_archived_at is None or ts > latest_archived_at else latest_archived_at
        if not eligible:
            continue
        grace_elapsed = bool(
            clock_trusted and all_trusted and latest_archived_at is not None and latest_archived_at <= now and now - latest_archived_at >= grace
        )
        plan.candidates.append(JobCandidate(job_id, [r["identifier"] for r in rows], max_seq, grace_elapsed))

    plan.candidates.sort(key=lambda c: c.last_archive_seq)
    if not plan.under_pressure:
        plan.candidates = [c for c in plan.candidates if c.grace_elapsed]
    return plan


def recycle_files_safe_to_remove(store: Store, recycle_dir: Path) -> list[Path]:
    """Recycle-bin copies of camera originals proven archived or intentionally deleted."""
    if not recycle_dir.is_dir():
        return []
    by_name: dict[str, str] = {}
    for row in store.non_present_media_with_originals():
        by_name[Path(row["original_path"]).name] = row["identifier"]
    out = []
    for path in recycle_dir.iterdir():
        identifier = by_name.get(path.name)
        if not identifier or not path.is_file():
            continue
        media = store.get_media(identifier)
        archived_original = any(f["file_role"] == "original" and f["status"] == ARCHIVED for f in store.files_for(identifier))
        if archived_original or (media is not None and store.is_tombstoned(identifier, media["job_identifier"])):
            out.append(path)
    return out
