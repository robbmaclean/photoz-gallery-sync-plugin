"""photobooth-app major version 9 adapter (verified against v9.2.2).

Imports of photobooth-app modules are done lazily: this module is imported while photobooth-app is still
discovering plugins, before ``photobooth.container`` can be imported without a circular import.
"""

from __future__ import annotations

import inspect
import logging
import threading
import time
import warnings
from collections.abc import Iterable
from pathlib import Path
from uuid import UUID

from ..core.models import MediaRecord
from ..core.util import normalize_uuid
from .photobooth_adapter import PhotoboothAdapter

logger = logging.getLogger(__name__)

# Upstream v9 PathType lacks ``cache_ok``; our read-only path queries would log this SAWarning. Harmless.
warnings.filterwarnings("ignore", message=r"TypeDecorator PathType\(\) will not produce a cache key")

# State machine activity older than this is treated as stale (protects against a missed final transition).
STALE_ACTIVITY_S = 10 * 60

EXPECTED_HOOK_ARGS = {
    "collection_files_added": {"files", "priority_modifier"},
    "collection_files_updated": {"files"},
    "collection_files_deleted": {"files"},
    "get_share_links": {"filepath_local", "identifier"},  # "revision" only exists since 9.2.1 and is not used
    # pluggy omits parameters with defaults (``mediaitem=None``) from argnames
    "sm_after_transition": {"source", "target", "event", "mediaitem_type"},
    "start": set(),
    "stop": set(),
    "get_stats": set(),
}
EXPECTED_MEDIAITEM_COLUMNS = {"id", "job_identifier", "revision", "media_type", "created_at", "show_in_gallery", "captured_original", "processed"}
EXPECTED_COLLECTION_METHODS = {"get_item", "delete_item", "get_items_relto_job"}


class PhotoboothV9Adapter(PhotoboothAdapter):
    def __init__(self, version: str) -> None:
        self._version = version
        self._busy = False
        self._busy_since = 0.0
        self._busy_lock = threading.Lock()

    # ------------------------------------------------------------------ lazy access to upstream internals
    @staticmethod
    def _container():
        from photobooth.container import container

        return container

    @staticmethod
    def _db():
        from photobooth.database.database import engine
        from photobooth.database.models import Cacheditem, Mediaitem

        return engine, Mediaitem, Cacheditem

    @staticmethod
    def _to_record(item) -> MediaRecord:
        return MediaRecord(
            identifier=normalize_uuid(item.id),
            job_identifier=normalize_uuid(item.job_identifier),
            revision=int(item.revision or 0),
            media_type=str(item.media_type),
            show_in_gallery=bool(item.show_in_gallery),
            created_at=item.created_at,
            processed=Path(item.processed),
            captured_original=Path(item.captured_original) if item.captured_original else None,
            sequence=int(item.rowid or 0),
        )

    # ------------------------------------------------------------------ PhotoboothAdapter
    @property
    def photobooth_version(self) -> str:
        return self._version

    def compatibility_problems(self) -> list[str]:
        problems: list[str] = []
        try:
            from photobooth.plugins import pm

            for name, expected in EXPECTED_HOOK_ARGS.items():
                caller = getattr(pm.hook, name, None)
                if caller is None or caller.spec is None:
                    problems.append(f"hook '{name}' not found")
                    continue
                argnames = set(caller.spec.argnames) - {"self"}
                if not expected.issubset(argnames):
                    problems.append(f"hook '{name}' has unexpected arguments {sorted(argnames)}")
        except Exception as exc:
            problems.append(f"cannot inspect plugin hooks: {exc}")
        try:
            _, Mediaitem, Cacheditem = self._db()
            columns = set(Mediaitem.__table__.columns.keys())
            missing = EXPECTED_MEDIAITEM_COLUMNS - columns
            if missing:
                problems.append(f"Mediaitem lacks columns {sorted(missing)}")
            if not {"mediaitem_id", "filepath"}.issubset(Cacheditem.__table__.columns.keys()):
                problems.append("Cacheditem schema changed")
        except Exception as exc:
            problems.append(f"cannot inspect database models: {exc}")
        try:
            from photobooth.services.collection import MediacollectionService

            for method in EXPECTED_COLLECTION_METHODS:
                if not callable(getattr(MediacollectionService, method, None)):
                    problems.append(f"MediacollectionService.{method} missing")
            if "check_representing_files_raise" not in inspect.signature(MediacollectionService.get_item).parameters:
                problems.append("MediacollectionService.get_item signature changed")
        except Exception as exc:
            problems.append(f"cannot inspect media collection service: {exc}")
        return problems

    def is_ready(self) -> bool:
        try:
            return bool(self._container().is_started())
        except Exception:
            return False

    def find_media_by_path(self, path: Path) -> MediaRecord | None:
        from sqlalchemy import or_, select
        from sqlalchemy.orm import Session

        engine, Mediaitem, _ = self._db()
        with Session(engine) as session:
            item = session.scalars(
                select(Mediaitem).where(or_(Mediaitem.processed == Path(path), Mediaitem.captured_original == Path(path))).limit(1)
            ).first()
            return self._to_record(item) if item else None

    def get_media(self, identifier: str) -> MediaRecord | None:
        from sqlalchemy import select
        from sqlalchemy.orm import Session

        engine, Mediaitem, _ = self._db()
        with Session(engine) as session:
            item = session.scalars(select(Mediaitem).where(Mediaitem.id == UUID(identifier))).one_or_none()
            return self._to_record(item) if item else None

    def get_job_media(self, job_identifier: str) -> list[MediaRecord]:
        items = self._container().mediacollection_service.get_items_relto_job(UUID(job_identifier))
        return sorted((self._to_record(i) for i in items), key=lambda r: r.sequence)

    def list_all_media(self) -> Iterable[MediaRecord]:
        # The public REST API hides collage components; a read-only model query includes them.
        from sqlalchemy import select
        from sqlalchemy.orm import Session

        engine, Mediaitem, _ = self._db()
        with Session(engine) as session:
            return [self._to_record(i) for i in session.scalars(select(Mediaitem).order_by(Mediaitem.rowid.asc())).all()]

    def delete_media(self, identifier: str) -> None:
        service = self._container().mediacollection_service
        try:
            item = service.get_item(UUID(identifier), check_representing_files_raise=False)
        except FileNotFoundError:
            return
        service.delete_item(item)

    def cache_files_for(self, identifier: str) -> list[Path]:
        from sqlalchemy import select
        from sqlalchemy.orm import Session

        engine, _, Cacheditem = self._db()
        with Session(engine) as session:
            stmt = select(Cacheditem.filepath).where(Cacheditem.mediaitem_id == UUID(identifier))
            return [Path(p) for p in session.scalars(stmt).all()]

    def media_dir(self) -> Path:
        from photobooth import MEDIA_PATH

        return Path(MEDIA_PATH).resolve()

    def recycle_dir(self) -> Path:
        from photobooth import RECYCLE_PATH

        return Path(RECYCLE_PATH).resolve()

    def is_processing_active(self) -> bool:
        with self._busy_lock:
            return self._busy and time.monotonic() - self._busy_since < STALE_ACTIVITY_S

    def configuration_warnings(self) -> list[str]:
        out = []
        try:
            from photobooth.appconfig import appconfig

            if appconfig.share.check_link_connection:
                out.append("Share > 'check link connection' is enabled: QR codes are hidden while the gallery is unreachable (disable it)")
        except Exception as exc:
            out.append(f"cannot inspect application settings: {exc}")
        return out

    # ------------------------------------------------------------------ v9 state machine integration
    def on_state_transition(self, target_id: str, target_is_final: bool) -> None:
        with self._busy_lock:
            if target_is_final:
                self._busy = False
            else:
                self._busy = True
                self._busy_since = time.monotonic()
