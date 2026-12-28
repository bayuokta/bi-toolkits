"""Direktori live workspace/dataset Power BI dengan cache in-memory.

Tidak ada database: daftar workspace, dataset, dan resolusi nama diambil dari
Power BI REST endpoint member lalu disimpan di memori proses dengan TTL pendek.
Cache dibersihkan saat sign-in/sign-out dan saat runtime shutdown.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from .errors import ExtractionError
from .powerbi_rest import PowerBIClient

CACHE_TTL_SECONDS = 300
PERSONAL_TYPES = {"personalgroup", "personal", "adminworkspace"}


def _silent(message: str) -> None:
    """Log default: tidak menampilkan apa pun."""


@dataclass(frozen=True)
class WorkspaceInfo:
    """Satu workspace untuk picker/daftar."""

    workspace_id: str
    name: str
    type: str = ""
    state: str = "Active"
    is_active: bool = True

    @property
    def label(self) -> str:
        return self.name or self.workspace_id


def _is_personal(workspace: WorkspaceInfo) -> bool:
    kind = workspace.type.casefold()
    if kind in PERSONAL_TYPES:
        return True
    name = workspace.name.casefold()
    return name.startswith("personalworkspace ") or name.startswith("my workspace")


def _principal_key(principal: Any) -> tuple[Any, ...]:
    tenant = str(getattr(principal, "tenant_id", "") or "")
    if getattr(principal, "is_user", False):
        return ("user", tenant)
    return ("sp", tenant, str(getattr(principal, "client_id", "") or ""))


class WorkspaceDirectory:
    """Cache ber-TTL untuk satu identitas (tidak menulis ke disk)."""

    def __init__(
        self,
        principal: Any,
        *,
        client_factory: Callable[[Any], PowerBIClient] | None = None,
        ttl_seconds: float = CACHE_TTL_SECONDS,
        log: Callable[[str], None] = _silent,
    ) -> None:
        self.principal = principal
        self._client_factory = client_factory or (lambda value: PowerBIClient(value, log=log))
        self._client: PowerBIClient | None = None
        self._ttl = max(1.0, float(ttl_seconds))
        self._lock = threading.RLock()
        self._workspaces: list[WorkspaceInfo] = []
        self._workspaces_at = 0.0
        self._datasets: dict[str, tuple[float, list[dict[str, Any]]]] = {}

    # -- lifecycle ---------------------------------------------------------
    def _get_client(self) -> PowerBIClient:
        if self._client is None:
            self._client = self._client_factory(self.principal)
        return self._client

    def close(self) -> None:
        with self._lock:
            client = self._client
            self._client = None
            self._workspaces = []
            self._workspaces_at = 0.0
            self._datasets.clear()
        if client is not None:
            client.close()

    def clear(self) -> None:
        with self._lock:
            self._workspaces = []
            self._workspaces_at = 0.0
            self._datasets.clear()

    # -- workspaces --------------------------------------------------------
    def _all_workspaces(self, *, refresh: bool = False) -> list[WorkspaceInfo]:
        now = time.monotonic()
        with self._lock:
            if (
                not refresh
                and self._workspaces
                and now - self._workspaces_at < self._ttl
            ):
                return list(self._workspaces)
        rows = self._get_client().workspaces()
        options: list[WorkspaceInfo] = []
        for row in rows:
            workspace_id = str(row.get("id") or "").strip()
            if not workspace_id:
                continue
            options.append(
                WorkspaceInfo(
                    workspace_id=workspace_id,
                    name=str(row.get("name") or ""),
                    type=str(row.get("type") or ""),
                    state=str(row.get("state") or "Active"),
                    is_active=True,
                )
            )
        options.sort(key=lambda item: (item.name.casefold(), item.workspace_id))
        with self._lock:
            self._workspaces = options
            self._workspaces_at = time.monotonic()
        return list(options)

    def list_workspaces(
        self, *, include_personal: bool = False, refresh: bool = False
    ) -> list[WorkspaceInfo]:
        options = self._all_workspaces(refresh=refresh)
        if include_personal:
            return options
        return [option for option in options if not _is_personal(option)]

    def get_workspace(
        self, workspace_id: str, *, refresh: bool = False
    ) -> WorkspaceInfo | None:
        target = str(workspace_id or "").strip().casefold()
        if not target:
            return None
        for option in self._all_workspaces(refresh=refresh):
            if option.workspace_id.casefold() == target:
                return option
        return None

    # -- datasets ----------------------------------------------------------
    def datasets(
        self, workspace_id: str, *, refresh: bool = False
    ) -> list[dict[str, Any]]:
        workspace = str(workspace_id or "").strip()
        if not workspace:
            raise ExtractionError("No workspace selected.")
        now = time.monotonic()
        with self._lock:
            cached = self._datasets.get(workspace)
            if cached is not None and not refresh and now - cached[0] < self._ttl:
                return [dict(item) for item in cached[1]]
        rows = self._get_client().datasets_in_group(workspace)
        clean = [item for item in rows if isinstance(item, dict) and item.get("id")]
        with self._lock:
            self._datasets[workspace] = (time.monotonic(), clean)
        return [dict(item) for item in clean]

    def dataset(
        self, workspace_id: str, dataset_id: str, *, refresh: bool = False
    ) -> dict[str, Any] | None:
        target = str(dataset_id or "").strip().casefold()
        if not target:
            return None
        for item in self.datasets(workspace_id, refresh=refresh):
            if str(item.get("id") or "").casefold() == target:
                return item
        return None

    # -- resolusi nama -----------------------------------------------------
    def resolve_names(
        self, workspace_id: str, dataset_id: str
    ) -> tuple[str, str]:
        workspace = self.get_workspace(workspace_id)
        if workspace is None or not workspace.name:
            raise ExtractionError(
                f"Workspace was not found in your accessible workspaces: {workspace_id}."
            )
        dataset = self.dataset(workspace.workspace_id, dataset_id)
        dataset_name = str((dataset or {}).get("name") or "")
        if not dataset_name:
            raise ExtractionError(
                "Semantic model was not found in workspace "
                f"'{workspace.name}': {dataset_id}."
            )
        return workspace.name, dataset_name


_DIRECTORY_LOCK = threading.RLock()
_DIRECTORIES: dict[tuple[Any, ...], WorkspaceDirectory] = {}


def get_directory(
    principal: Any,
    *,
    client_factory: Callable[[Any], PowerBIClient] | None = None,
    log: Callable[[str], None] = _silent,
) -> WorkspaceDirectory:
    """Direktori bersama per identitas (cache in-memory lintas request)."""
    principal.validate()
    key = _principal_key(principal)
    with _DIRECTORY_LOCK:
        directory = _DIRECTORIES.get(key)
        if directory is None or client_factory is not None:
            directory = WorkspaceDirectory(
                principal, client_factory=client_factory, log=log
            )
            if client_factory is None:
                _DIRECTORIES[key] = directory
        return directory


def clear_workspace_cache() -> None:
    """Tutup dan buang semua cache direktori (sign-out/shutdown/uji)."""
    with _DIRECTORY_LOCK:
        directories = list(_DIRECTORIES.values())
        _DIRECTORIES.clear()
    for directory in directories:
        directory.close()


def list_workspaces(
    principal: Any, *, include_personal: bool = False
) -> list[WorkspaceInfo]:
    return get_directory(principal).list_workspaces(
        include_personal=include_personal
    )


def get_workspace(principal: Any, workspace_id: str) -> WorkspaceInfo | None:
    return get_directory(principal).get_workspace(workspace_id)


def datasets(principal: Any, workspace_id: str) -> list[dict[str, Any]]:
    return get_directory(principal).datasets(workspace_id)


def resolve_names(
    principal: Any, workspace_id: str, dataset_id: str
) -> tuple[str, str]:
    return get_directory(principal).resolve_names(workspace_id, dataset_id)


__all__ = [
    "CACHE_TTL_SECONDS",
    "WorkspaceDirectory",
    "WorkspaceInfo",
    "clear_workspace_cache",
    "datasets",
    "get_directory",
    "get_workspace",
    "list_workspaces",
    "resolve_names",
]
