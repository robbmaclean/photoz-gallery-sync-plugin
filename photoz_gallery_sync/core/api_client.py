"""HTTPS client for the Photoz gallery integration API (v1). See docs/api-contract.md and docs/openapi.yaml."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

logger = logging.getLogger(__name__)

PLUGIN_USER_AGENT = "photoz-gallery-sync-plugin"


class Outcome(Enum):
    SUCCESS = "success"
    RETRY = "retry"  # network error, timeout, 5xx, 429, unverifiable response
    AUTH = "auth"  # 401/403: credentials invalid or device not authorized
    UNSUPPORTED = "unsupported"  # 426 or unsupported_* error codes
    CONFLICT = "conflict"  # 409: immutable content conflict
    DELETED = "deleted"  # 410: tombstoned media or job
    REJECTED = "rejected"  # other 4xx: request will not succeed as-is


@dataclass
class ApiResult:
    outcome: Outcome
    status_code: int | None = None
    body: dict[str, Any] = field(default_factory=dict)
    error_code: str | None = None
    message: str = ""
    retry_after: float | None = None

    @property
    def ok(self) -> bool:
        return self.outcome is Outcome.SUCCESS


def classify(status_code: int, body: dict[str, Any], retry_after: float | None = None) -> ApiResult:
    error = body.get("error") if isinstance(body.get("error"), dict) else {}
    code = error.get("code")
    message = str(error.get("message") or "")
    if 200 <= status_code < 300:
        outcome = Outcome.SUCCESS
    elif status_code in (401, 403):
        outcome = Outcome.AUTH
    elif status_code == 426 or (code or "").startswith("unsupported_"):
        outcome = Outcome.UNSUPPORTED
    elif status_code == 409:
        outcome = Outcome.CONFLICT
    elif status_code == 410:
        outcome = Outcome.DELETED
    elif status_code in (408, 425, 429) or status_code >= 500 or error.get("retryable") is True:
        outcome = Outcome.RETRY
    else:
        outcome = Outcome.REJECTED
    return ApiResult(outcome, status_code, body, code, message or f"HTTP {status_code}", retry_after)


class GalleryClient:
    def __init__(
        self,
        api_base_url: str,
        device_id: str,
        token: str,
        photobooth_version: str,
        plugin_version: str,
        timeout: tuple[float, float] = (10.0, 120.0),
    ) -> None:
        self.api_base_url = api_base_url.rstrip("/")
        self.device_id = device_id
        self.timeout = timeout
        self._session = requests.Session()
        self._session.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "User-Agent": f"{PLUGIN_USER_AGENT}/{plugin_version} photobooth-app/{photobooth_version}",
                "X-Photobooth-Version": photobooth_version,
                "X-Plugin-Version": plugin_version,
            }
        )

    def close(self) -> None:
        self._session.close()

    def _request(self, method: str, path: str, **kwargs) -> ApiResult:
        url = f"{self.api_base_url}{path}"
        try:
            response = self._session.request(method, url, timeout=self.timeout, allow_redirects=False, **kwargs)
        except requests.RequestException as exc:
            # Never include the exception's request details; they may contain headers.
            return ApiResult(Outcome.RETRY, None, {}, "network_error", f"{type(exc).__name__}")
        try:
            body = response.json() if response.content else {}
            if not isinstance(body, dict):
                body = {"data": body}
        except ValueError:
            body = {}
        retry_after = None
        if response.headers.get("Retry-After", "").isdigit():
            retry_after = float(response.headers["Retry-After"])
        return classify(response.status_code, body, retry_after)

    def upload_media(self, metadata: dict[str, Any], file_path: Path) -> ApiResult:
        with open(file_path, "rb") as fh:
            files = {
                "metadata": (None, json.dumps(metadata), "application/json"),
                "file": (metadata["filename"], fh, metadata["content_type"]),
            }
            return self._request("POST", "/media", files=files)

    def get_media(self, identifier: str) -> ApiResult:
        return self._request("GET", f"/media/{quote(identifier)}")

    def register_share_token(self, identifier: str, token_hash: str, created_at: str, created_at_trusted: bool) -> ApiResult:
        payload = {
            "device_id": self.device_id,
            "photo_share_token_hash": token_hash,
            "token_created_at": created_at,
            "token_created_at_trusted": created_at_trusted,
        }
        return self._request("PUT", f"/media/{quote(identifier)}/share-token", json=payload)

    def post_deletion(self, operation_id: str, scope: str, target_identifier: str) -> ApiResult:
        payload = {"operation_id": operation_id, "device_id": self.device_id, "scope": scope, "identifier": target_identifier}
        return self._request("POST", "/deletions", json=payload)

    def get_deletions(self, cursor: str | None, limit: int = 100) -> ApiResult:
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        return self._request("GET", "/deletions", params=params)

    def get_event_settings(self, event_id: str) -> ApiResult:
        return self._request("GET", f"/events/{quote(event_id)}/settings")
