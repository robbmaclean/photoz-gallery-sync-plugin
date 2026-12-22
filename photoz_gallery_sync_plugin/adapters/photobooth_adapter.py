"""Version-independent interface to photobooth-app.

All photobooth-app version-specific behavior lives in implementations of this interface
(see ``photobooth_v9_adapter.py``). The core never imports photobooth-app directly.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable
from pathlib import Path

from ..core.models import MediaRecord


class PhotoboothAdapter(ABC):
    @property
    @abstractmethod
    def photobooth_version(self) -> str:
        """Installed photobooth-app version, e.g. ``9.2.2``."""

    @abstractmethod
    def compatibility_problems(self) -> list[str]:
        """Empty when every integration point this adapter relies on is present and has the expected shape."""

    @abstractmethod
    def is_ready(self) -> bool:
        """True once the application's services are started and the media database can be used."""

    @abstractmethod
    def find_media_by_path(self, path: Path) -> MediaRecord | None:
        """Media item whose processed file or camera original is ``path`` (read-only lookup)."""

    @abstractmethod
    def get_media(self, identifier: str) -> MediaRecord | None: ...

    @abstractmethod
    def get_job_media(self, job_identifier: str) -> list[MediaRecord]:
        """All items of a capture job ordered by capture order (oldest first)."""

    @abstractmethod
    def list_all_media(self) -> Iterable[MediaRecord]:
        """Every media item including hidden collage components, oldest first."""

    @abstractmethod
    def delete_media(self, identifier: str) -> None:
        """Delete one item using the application's own deletion mechanism (DB row, files, notifications)."""

    @abstractmethod
    def cache_files_for(self, identifier: str) -> list[Path]:
        """Derived cache files (thumbnails/previews) belonging to a media item. Read-only."""

    @abstractmethod
    def media_dir(self) -> Path: ...

    @abstractmethod
    def recycle_dir(self) -> Path: ...

    @abstractmethod
    def is_processing_active(self) -> bool:
        """True while a capture job is running (counting, capture, approval, processing, presenting)."""

    def configuration_warnings(self) -> list[str]:
        """Application settings that undermine plugin guarantees (reported, never changed automatically)."""
        return []
