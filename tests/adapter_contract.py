"""Behavioral contract every PhotoboothAdapter implementation must satisfy.

Run against the in-memory fake (always) and against the real v9 adapter when photobooth-app is installed.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from pathlib import Path

from photoz_gallery_sync_plugin.adapters.photobooth_adapter import PhotoboothAdapter


def check_adapter_contract(adapter: PhotoboothAdapter, create_collage_job: Callable[[], tuple[list[str], str]]) -> None:
    """``create_collage_job`` adds hidden components plus one collage through the application and returns their identifiers."""
    assert adapter.compatibility_problems() == []
    assert adapter.photobooth_version.split(".")[0].isdigit()
    assert adapter.is_ready()

    components, composite = create_collage_job()
    record = adapter.get_media(composite)
    assert record is not None and record.identifier == composite
    assert record.is_composite and record.show_in_gallery
    assert str(uuid.UUID(record.job_identifier)) == record.job_identifier

    job = adapter.get_job_media(record.job_identifier)
    assert [m.identifier for m in job] == [*components, composite], "job items must be in capture order"
    assert all(not m.show_in_gallery and m.media_type == "image" for m in job[:-1])
    assert {m.identifier for m in adapter.list_all_media()} >= {*components, composite}, "hidden components must be listed"

    first = adapter.get_media(components[0])
    assert first is not None and first.captured_original is not None
    assert adapter.find_media_by_path(first.processed) == first
    assert adapter.find_media_by_path(first.captured_original).identifier == first.identifier
    assert adapter.find_media_by_path(Path("media/processed_full/does-not-exist.jpg")) is None
    assert adapter.get_media(str(uuid.uuid4())) is None

    adapter.delete_media(components[0])
    assert adapter.get_media(components[0]) is None
    adapter.delete_media(components[0])  # deleting a missing item is a no-op
    assert [m.identifier for m in adapter.get_job_media(record.job_identifier)] == [*components[1:], composite]
    assert adapter.media_dir().is_dir()
