"""Test doubles that simulate photobooth-app v9 behavior verified in docs/upstream-v9.2.2-findings.md."""

from __future__ import annotations

import itertools
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from photoz_gallery_sync_plugin.adapters.photobooth_adapter import PhotoboothAdapter
from photoz_gallery_sync_plugin.core.models import MediaRecord


class FakeClock:
    def __init__(self) -> None:
        self.mono = 1000.0
        self.wall = datetime(2026, 12, 22, 18, 0, tzinfo=UTC)
        self.trusted = True
        self.boot = "boot-1"

    def now(self) -> datetime:
        return self.wall

    def monotonic(self) -> float:
        return self.mono

    def boot_id(self) -> str:
        return self.boot

    def is_trusted(self) -> bool:
        return self.trusted

    def advance(self, seconds: float) -> None:
        self.mono += seconds
        self.wall += timedelta(seconds=seconds)


class FakeAdapter(PhotoboothAdapter):
    """In-memory photobooth-app: items, files on disk, hooks fired like v9.2.2."""

    def __init__(self, root: Path, version: str = "9.2.2") -> None:
        self.root = root
        self.processed_dir = root / "media" / "processed_full"
        self.original_dir = root / "media" / "camera_original"
        self.cache_dir = root / "cache"
        self._recycle = root / "recycle"
        for d in (self.processed_dir, self.original_dir, self.cache_dir, self._recycle):
            d.mkdir(parents=True, exist_ok=True)
        self.items: dict[str, MediaRecord] = {}
        self.cache: dict[str, list[Path]] = {}
        self.engine = None  # set by tests; receives hooks like the pluggy plugin would
        self.ready = True
        self.busy = False
        self.version = version
        self.delete_to_recycle = True
        self._seq = itertools.count(1)
        self._names = itertools.count(1)
        self.on_get_media = None  # optional callback to simulate concurrent edits

    # ---- PhotoboothAdapter
    @property
    def photobooth_version(self) -> str:
        return self.version

    def compatibility_problems(self) -> list[str]:
        return []

    def is_ready(self) -> bool:
        return self.ready

    def find_media_by_path(self, path: Path) -> MediaRecord | None:
        for item in self.items.values():
            if Path(path) in (item.processed, item.captured_original):
                return item
        return None

    def get_media(self, identifier: str) -> MediaRecord | None:
        if self.on_get_media:
            self.on_get_media(identifier)
        return self.items.get(identifier)

    def get_job_media(self, job_identifier: str) -> list[MediaRecord]:
        return sorted((i for i in self.items.values() if i.job_identifier == job_identifier), key=lambda i: i.sequence)

    def list_all_media(self):
        return sorted(self.items.values(), key=lambda i: i.sequence)

    def delete_media(self, identifier: str) -> None:
        self.app_delete(identifier)

    def cache_files_for(self, identifier: str) -> list[Path]:
        return list(self.cache.get(identifier, []))

    def media_dir(self) -> Path:
        return self.root / "media"

    def recycle_dir(self) -> Path:
        return self._recycle

    def is_processing_active(self) -> bool:
        return self.busy

    # ---- simulated application behavior
    def _new_item(self, job: str, media_type: str, show: bool, with_original: bool, suffix: str = ".jpg") -> MediaRecord:
        name = f"20261222-{next(self._names):06d}{'' if show else '_hidden'}{suffix}"
        processed = self.processed_dir / name
        processed.write_bytes(os.urandom(2048))
        original = None
        if with_original:
            original = self.original_dir / name
            original.write_bytes(os.urandom(4096))
        identifier = str(uuid.uuid4())
        record = MediaRecord(
            identifier=identifier,
            job_identifier=job,
            revision=0,
            media_type=media_type,
            show_in_gallery=show,
            created_at=datetime(2026, 12, 22, 18, 0),
            processed=processed,
            captured_original=original,
            sequence=next(self._seq),
        )
        cache_file = self.cache_dir / f"{uuid.uuid4().hex}_thumb.jpg"
        cache_file.write_bytes(b"thumb")
        self.cache[identifier] = [cache_file]
        return record

    def _add(self, record: MediaRecord) -> None:
        """MediacollectionService.add_item: commit, then hooks for processed and original."""
        self.items[record.identifier] = record
        if self.engine:
            self.engine.on_files_added([record.processed])
            if record.captured_original:
                self.engine.on_files_added([record.captured_original])

    def capture_image(self) -> MediaRecord:
        record = self._new_item(str(uuid.uuid4()), "image", True, True)
        self._add(record)
        return record

    def capture_video(self) -> MediaRecord:
        record = self._new_item(str(uuid.uuid4()), "video", True, True, suffix=".mp4")
        self._add(record)
        return record

    def capture_collage(self, n: int = 4, media_type: str = "collage") -> tuple[list[MediaRecord], MediaRecord]:
        job = str(uuid.uuid4())
        components = [self._new_item(job, "image", False, True) for _ in range(n)]
        composite = self._new_item(job, media_type, True, False)
        for record in [*components, composite]:
            self._add(record)
        return components, composite

    def apply_filter(self, identifier: str, *, fire_hook: bool = True) -> MediaRecord:
        """api_applyfilter: overwrite processed file in place, increment revision, commit, then hook."""
        old = self.items[identifier]
        old.processed.write_bytes(os.urandom(2048))
        new = MediaRecord(**{**old.__dict__, "revision": old.revision + 1})
        self.items[identifier] = new
        if fire_hook and self.engine:
            self.engine.on_files_updated([new.processed])
        return new

    def app_delete(self, identifier: str) -> None:
        """MediacollectionService.delete_item: DB row, files (original to recycle), then hook."""
        item = self.items.pop(identifier, None)
        if item is None:
            return
        if item.captured_original and item.captured_original.exists():
            if self.delete_to_recycle:
                item.captured_original.rename(self._recycle / item.captured_original.name)
            else:
                item.captured_original.unlink()
        item.processed.unlink(missing_ok=True)
        if self.engine:
            self.engine.on_files_deleted([item.processed])

    def clear_all(self) -> None:
        """Bulk clear: removes everything without emitting deletion hooks."""
        for item in list(self.items.values()):
            item.processed.unlink(missing_ok=True)
            if item.captured_original:
                item.captured_original.unlink(missing_ok=True)
        self.items.clear()
