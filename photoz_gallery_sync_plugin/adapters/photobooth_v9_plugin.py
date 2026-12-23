"""photobooth-app v9 plugin: pluggy hook implementations that delegate to the version-independent engine."""

from __future__ import annotations

import inspect
import logging
import os
from pathlib import Path
from uuid import UUID

from photobooth.models.genericstats import GenericStats, SubList, SubStats
from photobooth.plugins import hookimpl
from photobooth.plugins.base_plugin import BasePlugin

from .. import __version__
from ..core.api_client import GalleryClient
from ..core.clock import Clock
from ..core.engine import SyncEngine
from ..core.settings import SyncSettings
from ..core.store import Store
from .adapter_factory import PhotoboothAdapterFactory, VersionSupport, classify_version, detect_photobooth_version
from .photobooth_v9_adapter import PhotoboothV9Adapter
from .photobooth_v9_config import CONFIG_FILE, PhotozGallerySyncConfig
from .single_instance import claim_single_instance

logger = logging.getLogger(__name__)

STATE_DIR = Path("photoz-gallery-sync")  # relative to photobooth-app's working directory (~/photobooth-data)


def hookimpl_mismatches() -> list[str]:
    """Hook implementations whose arguments the installed photobooth-app does not provide.

    pluggy raises on such a mismatch while photobooth-app registers plugins, which would stop the whole application,
    so the factory checks this first and registers the inert plugin instead.
    """
    from photobooth.plugins import pm  # already initialized with all hookspecs when plugins are imported

    problems = []
    for name, member in vars(PhotozGallerySyncV9).items():
        if not callable(member) or not hasattr(member, "photobooth-app_impl"):
            continue
        caller = getattr(pm.hook, name, None)
        if caller is None or caller.spec is None:
            continue  # unknown hooks are allowed by pluggy and never called
        params = inspect.signature(member).parameters.values()
        required = {p.name for p in params if p.name != "self" and p.default is inspect.Parameter.empty}
        missing = required - set(caller.spec.argnames)
        if missing:
            problems.append(f"{name} needs {sorted(missing)} which photobooth-app does not provide")
    return problems


def _other_copies(own: object) -> list[str]:
    """Names of other registered copies of this plugin (e.g. a legacy directory install under another name)."""
    from photobooth.plugins import pm

    return [name for name, plugin in pm.list_name_plugin() if plugin is not own and name.split(".")[0].startswith("photoz_gallery_sync")]


def _restrict_permissions(path: Path, mode: int) -> None:
    if os.name == "posix" and path.exists():
        try:
            os.chmod(path, mode)
        except OSError as exc:
            logger.warning(f"could not restrict permissions of {path}: {exc}")


class PhotozGallerySyncV9(BasePlugin[PhotozGallerySyncConfig]):
    def __init__(self) -> None:
        claim_single_instance()
        super().__init__()
        self._config = PhotozGallerySyncConfig()
        self._adapter: PhotoboothV9Adapter | None = None
        self._store: Store | None = None
        self._client: GalleryClient | None = None
        self._engine: SyncEngine | None = None
        self._status = "not started"
        self._warnings: list[str] = []

    def __str__(self) -> str:
        return "Photoz Gallery Sync"

    # ------------------------------------------------------------------ lifecycle
    @hookimpl
    def start(self) -> None:
        try:
            self._start()
        except Exception as exc:
            self._status = f"failed to start: {type(exc).__name__}: {exc}"
            logger.exception("photoz-gallery-sync failed to start; photo booth continues without synchronization")
            self._teardown()

    def _start(self) -> None:
        cfg = self._config
        _restrict_permissions(Path(CONFIG_FILE), 0o600)
        if not cfg.connection.enabled:
            self._status = "disabled"
            logger.info("photoz-gallery-sync is disabled")
            return

        duplicates = _other_copies(self)
        if duplicates:
            self._status = f"disabled: another copy of this plugin is registered ({', '.join(duplicates)}); remove it from ./plugins/"
            logger.error(f"photoz-gallery-sync {self._status}")
            return

        version = detect_photobooth_version()
        support = classify_version(version)
        if support is VersionSupport.UNSUPPORTED:
            self._status = f"disabled: photobooth-app {version} is not a supported major version for this plugin"
            logger.error(f"photoz-gallery-sync {self._status}")
            return

        adapter = PhotoboothAdapterFactory.create(version)
        assert isinstance(adapter, PhotoboothV9Adapter)
        problems = adapter.compatibility_problems()
        if problems:
            self._status = "disabled: incompatible photobooth-app internals: " + "; ".join(problems)
            logger.error(f"photoz-gallery-sync {self._status}")
            return

        state_dir = STATE_DIR.resolve()
        settings = SyncSettings(
            gallery_base_url=cfg.connection.gallery_base_url,
            device_id=cfg.connection.device_id,
            device_api_token=cfg.connection.device_api_token.get_secret_value(),
            state_dir=state_dir,
            sync_interval_s=float(cfg.connection.sync_interval_seconds),
            # never delete locally when compatibility is uncertain
            retention_enabled=cfg.retention.enabled
            and (support is VersionSupport.VERIFIED or cfg.advanced.allow_retention_on_untested_photobooth_version),
            retention_dry_run=cfg.retention.dry_run,
            retention_grace_hours=cfg.retention.grace_period_hours,
            min_free_space_gib=cfg.retention.min_free_space_gib,
            min_free_space_percent=cfg.retention.min_free_space_percent,
        )
        problems = settings.problems()
        if problems:
            self._status = "disabled: " + "; ".join(problems)
            logger.error(f"photoz-gallery-sync {self._status}")
            return

        state_dir.mkdir(parents=True, exist_ok=True)
        _restrict_permissions(state_dir, 0o700)
        self._adapter = adapter
        self._store = Store(state_dir / "state.sqlite")
        self._client = GalleryClient(
            settings.api_base_url,
            settings.device_id,
            settings.device_api_token,
            photobooth_version=adapter.photobooth_version,
            plugin_version=__version__,
            timeout=(settings.connect_timeout_s, settings.read_timeout_s),
        )
        self._engine = SyncEngine(settings, adapter, self._store, self._client, Clock(), plugin_version=__version__)
        self._engine.start()
        self._status = f"running (photobooth-app {version}, {support.value})"
        logger.info(f"photoz-gallery-sync {self._status}")
        self._warnings = adapter.configuration_warnings()
        if support is VersionSupport.UNVERIFIED:
            self._warnings.append(
                f"photobooth-app {version} has not been tested with this plugin; synchronization runs, automatic local "
                "retention stays off unless Advanced > allow retention on untested photobooth-app version is enabled"
            )
        for warning in self._warnings:
            logger.warning(f"photoz-gallery-sync: {warning}")

    @hookimpl
    def stop(self) -> None:
        try:
            self._teardown()
        except Exception:
            logger.exception("photoz-gallery-sync failed to stop cleanly")

    def _teardown(self) -> None:
        engine, client, store = self._engine, self._client, self._store
        self._engine = self._client = self._store = self._adapter = None  # hooks become no-ops first
        stopped = engine.stop() if engine else True
        if not stopped:
            return  # the daemon worker exits after its current request; closing now could corrupt its work
        if client:
            client.close()
        if store:
            store.close()

    # ------------------------------------------------------------------ media collection hooks
    @hookimpl
    def collection_files_added(self, files: list[Path], priority_modifier: int) -> None:
        engine = self._engine
        if engine:
            engine.on_files_added(files)

    @hookimpl
    def collection_files_updated(self, files: list[Path]) -> None:
        engine = self._engine
        if engine:
            engine.on_files_updated(files)

    @hookimpl
    def collection_files_deleted(self, files: list[Path]) -> None:
        engine = self._engine
        if engine:
            engine.on_files_deleted(files)

    # ``revision`` is omitted on purpose: photobooth-app 9.0.0-9.2.0 do not pass it and pluggy rejects extra arguments
    @hookimpl
    def get_share_links(self, filepath_local: Path, identifier: UUID) -> list[str]:
        engine = self._engine
        return engine.share_links(identifier) if engine else []

    # ------------------------------------------------------------------ state machine
    @hookimpl
    def sm_after_transition(self, source, target, event, mediaitem_type, mediaitem=None) -> None:
        try:
            adapter = self._adapter
            if adapter:
                adapter.on_state_transition(str(getattr(target, "id", target)), bool(getattr(target, "final", False)))
        except Exception:
            logger.exception("photoz-gallery-sync state tracking failed")

    # ------------------------------------------------------------------ admin dashboard
    @hookimpl
    def get_stats(self) -> GenericStats | None:
        if self._status == "disabled":
            return None
        out = GenericStats(id="hook-plugin-photoz-gallery-sync", name="Photoz Gallery Sync")
        out.stats.append(SubStats("status", self._status))
        out.stats.append(SubStats("plugin version", __version__))
        for warning in self._warnings:
            out.stats.append(SubStats("warning", warning))
        if self._engine:
            try:
                s = self._engine.stats()
                out.stats.append(
                    SubList(
                        name="Queue",
                        val=[
                            SubStats("pending uploads", s["pending_uploads"]),
                            SubStats("archived files", s["archived_files"]),
                            SubStats("conflicts", s["conflicts"]),
                            SubStats("rejected", s["rejected"]),
                            SubStats("lost snapshots", s["lost"]),
                            SubStats("deletions to send", s["deletions_pending_remote"]),
                            SubStats("deletions to apply", s["deletions_pending_local"]),
                            SubStats("unregistered share tokens", s["tokens_unregistered"]),
                            SubStats("revision gaps", s["revision_gaps"]),
                        ],
                    )
                )
                out.stats.append(SubStats("paused", s["paused"]))
                out.stats.append(SubStats("last success", s["last_success_at"]))
                out.stats.append(SubStats("last error", s["last_error"]))
                out.stats.append(SubStats("retention", s["retention"]))
                out.stats.append(SubStats("free space", s["free_gib"], decimals=1, unit="GiB"))
                if s["storage_alert"]:
                    out.stats.append(SubStats("storage alert", s["storage_alert"]))
            except Exception as exc:
                out.stats.append(SubStats("error", f"cannot gather stats: {exc}"))
        return out
