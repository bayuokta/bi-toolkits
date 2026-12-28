"""Presenter halaman Lineage: picker workspace/item dan graph live Fabric."""

from __future__ import annotations

from typing import Any, Mapping

from core.analysis_export import safe_name, write_lineage_image
from core.errors import ExtractionError
from core.item_lineage import (
    DEFAULT_DEPTH,
    DIRECTIONS,
    ITEM_TYPE_LABELS,
    ITEM_TYPE_ORDER,
    MAX_DEPTH,
    build_item_lineage,
    workspace_items,
    write_item_lineage_csv,
)
from core.paths import outputs_dir
from core.requests import normalize_guid
from core.workspace_directory import get_workspace

from ..settings_store import SettingsStore
from .service_picker import workspace_label, workspace_picklist

DEFAULT_DIRECTION = "both"


def build_state(store: SettingsStore) -> dict[str, Any]:
    """Daftar workspace live dan opsi tampilan untuk halaman Lineage."""
    options, _duplicates, hint = workspace_picklist(store)
    return {
        "hint": hint,
        "workspaces": [
            {
                "id": option.workspace_id,
                "name": option.name,
                "label": workspace_label(option),
            }
            for option in options
        ],
        "direction": DEFAULT_DIRECTION,
        "depth": DEFAULT_DEPTH,
        "max_depth": MAX_DEPTH,
        "directions": list(DIRECTIONS),
        "item_types": [
            {"value": key, "label": ITEM_TYPE_LABELS[key]}
            for key in sorted(ITEM_TYPE_LABELS, key=lambda item: ITEM_TYPE_ORDER[item])
        ],
    }


def items_payload(store: SettingsStore, workspace_id: str) -> dict[str, Any]:
    """Daftar item workspace (lima tipe yang didukung) untuk picker."""
    workspace = normalize_guid(workspace_id, "Workspace ID")
    principal = store.auth()
    principal.validate()
    option = get_workspace(principal, workspace)
    if option is None:
        raise ExtractionError(
            "Workspace was not found in your accessible workspaces. "
            "Reload the list and try again."
        )
    data = workspace_items(principal, workspace)
    return {
        "workspace": {
            "id": option.workspace_id,
            "name": option.name,
            "label": workspace_label(option),
        },
        "items": data.get("items") or [],
        "warnings": data.get("warnings") or [],
        "counts": data.get("counts") or {},
    }


def _workspace_for(principal: Any, workspace_id: str) -> dict[str, str]:
    option = get_workspace(principal, workspace_id)
    if option is None:
        raise ExtractionError(
            "Workspace was not found in your accessible workspaces. "
            "Reload the list and try again."
        )
    return {
        "id": option.workspace_id,
        "name": option.name,
        "label": workspace_label(option),
    }


def graph_payload(
    store: SettingsStore,
    workspace_id: str,
    item_id: str,
    *,
    item_type: str = "",
    item_name: str = "",
    direction: str = DEFAULT_DIRECTION,
    depth: int = DEFAULT_DEPTH,
    refresh: bool = False,
) -> dict[str, Any]:
    """Muat graph lineage satu item dari Fabric relations (beta)."""
    workspace = normalize_guid(workspace_id, "Workspace ID")
    item = normalize_guid(item_id, "Item ID")
    principal = store.auth()
    principal.validate()
    workspace_info = _workspace_for(principal, workspace)
    result = build_item_lineage(
        principal,
        workspace,
        item,
        item_type=str(item_type or ""),
        item_name=str(item_name or ""),
        workspace_name=workspace_info["name"],
        direction=direction,
        depth=depth,
        refresh=bool(refresh),
    )
    result["workspace"] = workspace_info
    return result


def export_csv(store: SettingsStore, payload: Mapping[str, Any]) -> dict[str, Any]:
    """Tulis graph lineage yang sedang dipilih ke CSV di ``outputs``."""
    result = graph_payload(
        store,
        str(payload.get("workspace_id") or ""),
        str(payload.get("item_id") or ""),
        item_type=str(payload.get("item_type") or ""),
        item_name=str(payload.get("item_name") or ""),
        direction=str(payload.get("direction") or DEFAULT_DIRECTION),
        depth=int(payload.get("depth") or DEFAULT_DEPTH),
        refresh=bool(payload.get("refresh")),
    )
    root_name = str((result.get("root") or {}).get("name") or "lineage")
    target = outputs_dir() / f"Lineage_{safe_name(root_name, 'lineage')}.csv"
    try:
        written = write_item_lineage_csv(target, result)
    except OSError as exc:
        raise ExtractionError(
            f"Could not write the lineage CSV: {exc}. Close the file if it is open."
        ) from exc
    return {
        "path": str(written),
        "size": written.stat().st_size if written.exists() else 0,
        "items": len((result.get("graph") or {}).get("nodes") or []),
    }


def export_image(
    store: SettingsStore, payload: Mapping[str, Any]
) -> dict[str, Any]:
    """Validasi dan tulis SVG/PNG kanvas Lineage yang dikirim klien."""
    data = payload or {}
    workspace_id = str(data.get("workspace_id") or "").strip()
    item_id = str(data.get("item_id") or "").strip()
    if not workspace_id or not item_id:
        raise ExtractionError("No lineage node selected.")
    result = graph_payload(
        store,
        workspace_id,
        item_id,
        item_type=str(data.get("item_type") or ""),
        item_name=str(data.get("item_name") or ""),
        direction=str(data.get("direction") or DEFAULT_DIRECTION),
        depth=int(data.get("depth") or DEFAULT_DEPTH),
    )
    root_name = str((result.get("root") or {}).get("name") or "lineage")
    image_format = str(data.get("format") or "svg").strip().lower()
    content = str(data.get("content") or data.get("data") or "")
    try:
        written = write_lineage_image(
            content,
            outputs_dir(),
            table="",
            name="",
            image_format=image_format,
            file_stem=f"Lineage_{safe_name(root_name, 'lineage')}",
        )
    except ValueError as exc:
        raise ExtractionError(str(exc)) from exc
    except OSError as exc:
        raise ExtractionError(
            f"Could not write the lineage image: {exc}. Close the file if it is open."
        ) from exc
    return {
        "path": str(written["path"]),
        "size": int(written["bytes"]),
        "format": str(written["format"]),
    }


__all__ = [
    "build_state",
    "export_csv",
    "export_image",
    "graph_payload",
    "items_payload",
]
