"""Admin Center configuration for photobooth-app v9 (pydantic-settings, persisted by photobooth-app)."""

from __future__ import annotations

from photobooth import CONFIG_PATH
from photobooth.services.config.baseconfig import BaseConfig
from photobooth.services.config.serializer import contextual_serializer_password
from pydantic import BaseModel, Field, SecretStr, SerializationInfo, field_serializer
from pydantic_settings import SettingsConfigDict

CONFIG_FILE = f"{CONFIG_PATH}plugin_photoz_gallery_sync.json"


class Connection(BaseModel):
    enabled: bool = Field(
        default=False,
        description="Enable Photoz Gallery Sync. Photos are always taken and stored locally; synchronization happens in the background.",
    )
    gallery_base_url: str = Field(
        default="https://photoz.robbmaclean.com",
        description="Base URL of the Photoz gallery (https only); the API is <base>/api/v1. QR codes shown on the booth link to "
        "<base>/share/<photo token>, for example https://photoz.robbmaclean.com/share/Xk3vQ9mT7pL2wR8sN4yB6cH1dF5gJ0aZ-eU_iO2tK7q. "
        "Every photo, collage or animation gets its own random 43-character token, created offline on the booth. The gallery uses "
        "it to authorize the guest and to open the correct event and photo; the link contains nothing else.",
    )
    device_id: str = Field(
        default="",
        description="Device ID of this photo booth. Tip: add the booth in the Photoz gallery under App settings → Photo booths; "
        "it shows the device ID and the device API token to copy here.",
    )
    device_api_token: SecretStr = Field(
        default=SecretStr(""),
        description="Device API token issued for this booth in the Photoz gallery (App settings → Photo booths). It authenticates "
        "the booth's uploads and deletions only; it is never shown in QR codes or logs.",
    )
    sync_interval_seconds: int = Field(
        default=60, ge=15, le=3600, description="Interval for periodic reconciliation and deletion sync. New photos are uploaded immediately."
    )

    @field_serializer("device_api_token")
    def contextual_serializer(self, value, info: SerializationInfo):
        return contextual_serializer_password(value, info)


class Retention(BaseModel):
    enabled: bool = Field(
        default=False,
        description="Automatically remove local media after it is verified archived in the gallery. Keep disabled until acceptance testing succeeds.",
    )
    dry_run: bool = Field(default=True, description="Only log what retention would remove. Disable to actually remove local media.")
    grace_period_hours: float = Field(
        default=24.0, ge=0, description="Keep archived media locally at least this long (requires a synchronized clock)."
    )
    min_free_space_gib: float = Field(default=5.0, ge=0, description="Minimum free space on the media filesystem in GiB.")
    min_free_space_percent: float = Field(
        default=15.0, ge=0, le=90, description="Minimum free space as percent of filesystem size (the larger rule wins)."
    )


class Advanced(BaseModel):
    allow_retention_on_untested_photobooth_version: bool = Field(
        default=False,
        description="Allow automatic local retention (deletes local media) on a photobooth-app 9.x release that has not been tested with "
        "this plugin. Synchronization runs on every 9.x release regardless of this setting.",
    )


class PhotozGallerySyncConfig(BaseConfig):
    model_config = SettingsConfigDict(
        title="Photoz Gallery Sync",
        json_file=CONFIG_FILE,
        env_prefix="photoz_gallery_sync-",
    )

    connection: Connection = Connection()
    retention: Retention = Retention()
    advanced: Advanced = Advanced()
