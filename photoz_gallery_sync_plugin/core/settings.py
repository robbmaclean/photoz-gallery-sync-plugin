"""Runtime settings for the core, decoupled from photobooth-app's configuration classes."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse


@dataclass(frozen=True)
class SyncSettings:
    gallery_base_url: str
    device_id: str
    device_api_token: str
    state_dir: Path
    sync_interval_s: float = 60.0
    retention_enabled: bool = False
    retention_dry_run: bool = True
    retention_grace_hours: float = 24.0
    min_free_space_gib: float = 5.0
    min_free_space_percent: float = 15.0
    connect_timeout_s: float = 10.0
    read_timeout_s: float = 120.0

    @property
    def base_url(self) -> str:
        return self.gallery_base_url.rstrip("/")

    @property
    def api_base_url(self) -> str:
        return f"{self.base_url}/api/v1"

    def share_url(self, token: str) -> str:
        return f"{self.base_url}/share/{token}"

    def problems(self) -> list[str]:
        out = []
        host = urlparse(self.base_url).hostname
        if not self.base_url.startswith("https://") and not (self.base_url.startswith("http://") and host in ("localhost", "127.0.0.1")):
            out.append("gallery base URL must use https:// (plain http is only allowed for localhost testing)")
        if not self.device_id.strip():
            out.append("device ID is not configured")
        if not self.device_api_token.strip():
            out.append("device API token is not configured")
        return out
