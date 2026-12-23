"""Picker workspace/report live untuk API web.

Daftar workspace, dataset, dan report diambil dari Power BI REST endpoint
member memakai identitas akun yang sedang login; cache in-memory dikelola
:mod:`core.workspace_directory`. Tidak ada katalog SQLite.
"""

from __future__ import annotations

from typing import Any, Callable

from core.api import ApiError
from core.errors import ExtractionError
from core.powerbi_rest import PowerBIClient
from core.workspace_directory import WorkspaceInfo, list_workspaces

EMPTY_WORKSPACE_HINT = (
    "No workspace was returned for this Microsoft 365 account. "
    "Sign in with an account that has workspace access."
)
# Alias kompatibilitas untuk pemanggil/uji lama.
EMPTY_CATALOG_HINT = EMPTY_WORKSPACE_HINT
MISSING_CREDENTIALS = (
    "Not signed in or credentials are incomplete; open Settings."
)


def workspace_picklist(
    store: Any,
    *,
    include_personal: bool = False,
) -> tuple[tuple[WorkspaceInfo, ...], set[str], str]:
    """``(options, nama duplikat, hint)`` dari daftar workspace live."""
    try:
        principal = store.auth()
        options = tuple(
            list_workspaces(principal, include_personal=include_personal)
        )
    except (ExtractionError, ApiError) as exc:
        return (), set(), str(exc) or MISSING_CREDENTIALS
    names = [option.name for option in options]
    duplicates = {name for name in set(names) if names.count(name) > 1}
    return options, duplicates, "" if options else EMPTY_WORKSPACE_HINT


def workspace_label(option: WorkspaceInfo) -> str:
    return f"{option.name} ({option.workspace_id[:8]})"


def report_label(item: dict[str, Any]) -> str:
    name = str(item.get("name") or item.get("id") or "")
    report_id = str(item.get("id") or "")
    label = f"{name} ({report_id[:8]})" if report_id else name
    return f"{label} [Paginated]" if is_paginated(item) else label


def is_paginated(item: dict[str, Any]) -> bool:
    return str(item.get("reportType") or "") == "PaginatedReport"


def workspace_contents(
    principal: Any,
    workspace_id: str,
    *,
    datasets: bool,
    reports: bool,
) -> dict[str, Any]:
    """Baca dataset/report satu workspace; dipanggil dari thread request."""
    client = PowerBIClient(principal)
    try:
        payload: dict[str, Any] = {"workspace_id": workspace_id}
        payload["datasets"] = (
            client.datasets_in_group(workspace_id) if datasets else []
        )
        payload["reports"] = (
            client.reports_in_group(workspace_id) if reports else []
        )
        return payload
    finally:
        client.close()


def contents_loader(
    principal: Any,
    workspace_id: str,
    *,
    datasets: bool,
    reports: bool,
) -> Callable[[], dict[str, Any]]:
    """Pembungkus agar mudah diganti di uji."""
    return lambda: workspace_contents(
        principal, workspace_id, datasets=datasets, reports=reports
    )
