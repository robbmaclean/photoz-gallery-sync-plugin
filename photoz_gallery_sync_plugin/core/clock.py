"""Clock trust detection.

A Raspberry Pi has no RTC, so after booting without network the wall clock may be wrong until NTP
synchronizes. We record whether the clock was synchronized when media was first seen, and the boot ID plus
monotonic time so a timestamp can be corrected later in the same boot once the clock is synchronized.
"""

from __future__ import annotations

import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

from .util import utc_now

_TIMESYNCD_FLAG = Path("/run/systemd/timesync/synchronized")
_BOOT_ID = Path("/proc/sys/kernel/random/boot_id")


class Clock:
    def __init__(self) -> None:
        self._cached_trust: tuple[float, bool] | None = None
        self._fallback_boot_id = f"process-{uuid.uuid4()}"

    def now(self) -> datetime:
        return utc_now()

    def monotonic(self) -> float:
        return time.monotonic()

    def boot_id(self) -> str:
        try:
            return _BOOT_ID.read_text().strip()
        except OSError:
            return self._fallback_boot_id

    def is_trusted(self) -> bool:
        if not sys.platform.startswith("linux"):
            return True  # development machines; detection is only implemented for Linux
        if _TIMESYNCD_FLAG.exists():
            return True
        now = time.monotonic()
        if self._cached_trust and now - self._cached_trust[0] < 30:
            return self._cached_trust[1]
        trusted = False
        try:
            result = subprocess.run(
                ["timedatectl", "show", "-p", "NTPSynchronized", "--value"], capture_output=True, text=True, timeout=2, check=False
            )
            trusted = result.stdout.strip() == "yes"
        except (OSError, subprocess.SubprocessError):
            trusted = False
        self._cached_trust = (now, trusted)
        return trusted
