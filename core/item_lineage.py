"""Lineage item live lewat Fabric REST beta ``relations``.

Tidak ada database: relasi diambil dari Fabric untuk satu item lalu disusun
menjadi graph upstream/downstream dengan cache in-memory ber-TTL pendek.
Semua item (semantic model, report, report paginated, dashboard, dataflow)
memakai endpoint yang sama.
"""

from __future__ import annotations

import csv
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable, Iterable

from .auth import EntraTokens, fabric_provider
from .errors import ExtractionError
from .fabric_api import FabricReportClient
from .powerbi_rest import PowerBIClient

DEFAULT_DEPTH = 3
MAX_DEPTH = 15
MAX_NODES = 300
CACHE_TTL_SECONDS = 300
DIRECTIONS = ("both", "upstream", "downstream")

Log = Callable[[str], None]


def _silent(_message: str) -> None:
    """Log default: tidak menampilkan apa pun."""


ITEM_TYPE_LABELS = {
    "semantic_model": "Semantic model",
    "report": "Report",
    "paginated_report": "Paginated report",
    "dashboard": "Dashboard",
    "dataflow": "Dataflow",
}

ITEM_TYPE_ORDER = {
    "semantic_model": 0,
    "report": 1,
    "paginated_report": 2,
    "dashboard": 3,
    "dataflow": 4,
}

# Nama tipe item dari respons Fabric -> kunci picker.
NODE_TYPE_TO_PICKER = {
    "semanticmodel": "semantic_model",
    "dataset": "semantic_model",
    "report": "report",
    "paginatedreport": "paginated_report",
    "dashboard": "dashboard",
    "dataflow": "dataflow",
    "dataflow-gen2": "dataflow",
}

PICKER_TO_NODE_TYPE = {
    "semantic_model": "SemanticModel",
    "report": "Report",
    "paginated_report": "PaginatedReport",
    "dashboard": "Dashboard",
    "dataflow": "DataFlow",
}

NODE_TYPE_LABELS = {
    "semanticmodel": "Semantic model",
    "dataset": "Semantic model",
    "report": "Report",
    "paginatedreport": "Paginated report",
    "dashboard": "Dashboard",
    "dataflow": "Dataflow",
    "dataflow-gen2": "Dataflow Gen2",
    "datamart": "Datamart",
    "lakehouse": "Lakehouse",
    "warehouse": "Warehouse",
}


def picker_type_for_node(node_type: str) -> str:
    return NODE_TYPE_TO_PICKER.get(str(node_type or "").strip().casefold(), "other")


def node_type_label(node_type: str) -> str:
    text = str(node_type or "").strip()
    if not text:
        return "Unknown"
    known = NODE_TYPE_LABELS.get(text.casefold())
    if known:
        return known
    spaced = ""
    for index, char in enumerate(text):
        if index and char.isupper() and not text[index - 1].isupper():
            spaced += " "
        spaced += char
    return spaced or text


def _principal_key(principal: Any) -> tuple[Any, ...]:
    tenant = str(getattr(principal, "tenant_id", "") or "")
    if getattr(principal, "is_user", False):
        return ("user", tenant, str(getattr(principal, "account", "") or ""))
    return ("sp", tenant, str(getattr(principal, "client_id", "") or ""))


_CACHE_LOCK = threading.RLock()
_CACHE: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}


def clear_item_lineage_cache() -> None:
    """Kosongkan cache relasi item (sign-out/shutdown/uji)."""
    with _CACHE_LOCK:
        _CACHE.clear()


def _cache_get(key: tuple[Any, ...]) -> dict[str, Any] | None:
    with _CACHE_LOCK:
        entry = _CACHE.get(key)
        if entry is None:
            return None
        expires, data = entry
        if time.monotonic() >= expires:
            _CACHE.pop(key, None)
            return None
        return data


def _cache_put(key: tuple[Any, ...], data: dict[str, Any]) -> None:
    with _CACHE_LOCK:
        _CACHE[key] = (time.monotonic() + CACHE_TTL_SECONDS, data)


# --------------------------------------------------------------- workspace items
def workspace_items(
    principal: Any,
    workspace_id: str,
    *,
    client_factory: Callable[[Any], Any] | None = None,
) -> dict[str, Any]:
    """Daftar semua item workspace yang didukung picker lineage.

    Sumber daftar tetap REST member Power BI (dataset, report, dashboard,
    dataflow). Kegagalan satu jenis endpoint dicatat sebagai warning agar jenis
    lain tetap bisa dipilih.
    """
    workspace = str(workspace_id or "").strip()
    if not workspace:
        raise ExtractionError("No workspace selected.")
    client = (client_factory or PowerBIClient)(principal)
    calls = (
        ("semantic models", client.datasets_in_group),
        ("reports", client.reports_in_group),
        ("dashboards", client.dashboards_in_group),
        ("dataflows", client.dataflows_in_group),
    )
    rows_by_kind: dict[str, list[dict[str, Any]]] = {}
    warnings: list[str] = []
    succeeded = 0
    try:
        for label, loader in calls:
            try:
                rows = loader(workspace)
            except Exception as exc:  # noqa: BLE001 - sebagian daftar tetap dipakai
                warnings.append(f"Could not list {label}: {exc}")
                rows_by_kind[label] = []
                continue
            succeeded += 1
            rows_by_kind[label] = [
                row for row in (rows or []) if isinstance(row, dict)
            ]
    finally:
        close = getattr(client, "close", None)
        if callable(close):
            close()
    if not succeeded and warnings:
        raise ExtractionError(warnings[0])

    items: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def add(
        item_id: Any,
        name: Any,
        item_type: str,
        subtype: str = "",
    ) -> None:
        ident = str(item_id or "").strip()
        if not ident:
            return
        key = (item_type, ident.casefold())
        if key in seen:
            return
        seen.add(key)
        label = name or ident
        items.append(
            {
                "id": ident,
                "name": str(label),
                "type": item_type,
                "type_label": ITEM_TYPE_LABELS.get(item_type, item_type),
                "node_type": PICKER_TO_NODE_TYPE.get(item_type, subtype or ""),
                "subtype": subtype,
            }
        )

    for row in rows_by_kind.get("semantic models", []):
        add(row.get("id"), row.get("name"), "semantic_model")
    for row in rows_by_kind.get("reports", []):
        report_type = str(row.get("reportType") or row.get("report_type") or "")
        paginated = "paginated" in report_type.casefold()
        add(
            row.get("id"),
            row.get("name"),
            "paginated_report" if paginated else "report",
            report_type or ("PaginatedReport" if paginated else "Report"),
        )
    for row in rows_by_kind.get("dashboards", []):
        add(
            row.get("id"),
            row.get("displayName") or row.get("name"),
            "dashboard",
            "Dashboard",
        )
    for row in rows_by_kind.get("dataflows", []):
        add(
            row.get("objectId") or row.get("id"),
            row.get("name") or row.get("displayName"),
            "dataflow",
            "DataFlow",
        )

    items.sort(
        key=lambda item: (
            ITEM_TYPE_ORDER.get(item["type"], 99),
            item["name"].casefold(),
            item["id"],
        )
    )
    return {
        "workspace_id": workspace,
        "items": items,
        "warnings": warnings,
        "counts": {
            key: sum(1 for item in items if item["type"] == key)
            for key in ITEM_TYPE_LABELS
        },
    }


# --------------------------------------------------------------- relations
def _fetch_relation_data(
    principal: Any,
    workspace_id: str,
    item_id: str,
    direction: str,
    *,
    fetcher: Callable[[str, str, str], dict[str, Any]] | None = None,
    client_holder: dict[str, Any] | None = None,
    refresh: bool = False,
    log: Log = _silent,
) -> dict[str, Any]:
    key = (
        _principal_key(principal),
        workspace_id.casefold(),
        item_id.casefold(),
        direction,
    )
    if not refresh:
        cached = _cache_get(key)
        if cached is not None:
            return cached
    if fetcher is not None:
        data = fetcher(workspace_id, item_id, direction)
    else:
        holder = client_holder if client_holder is not None else {}
        client = holder.get("client")
        if client is None:
            tokens = EntraTokens(principal)
            client = FabricReportClient(fabric_provider(tokens), log=log)
            holder["client"] = client
        data = client.get_item_relations(workspace_id, item_id, direction)
    if not isinstance(data, dict):
        raise ExtractionError(
            "The Fabric relations response is not a JSON object."
        )
    _cache_put(key, data)
    return data


def _merge_responses(
    responses: Iterable[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, str], set[tuple[str, str, str]]]:
    items: dict[str, dict[str, Any]] = {}
    workspace_names: dict[str, str] = {}
    relations: set[tuple[str, str, str]] = set()
    for data in responses:
        for row in data.get("items") or []:
            if not isinstance(row, dict):
                continue
            ident = str(row.get("id") or "").strip().casefold()
            if not ident:
                continue
            existing = items.get(ident) or {}
            merged = dict(existing)
            for field in ("type", "displayName", "name", "workspaceId"):
                value = row.get(field)
                if value not in (None, ""):
                    merged[field] = value
            merged["id"] = ident
            items[ident] = merged
        for row in data.get("workspaces") or []:
            if not isinstance(row, dict):
                continue
            wid = str(row.get("id") or row.get("objectId") or "").strip()
            if not wid:
                continue
            name = str(row.get("displayName") or row.get("name") or "")
            if name:
                workspace_names[wid.casefold()] = name
        for row in data.get("relations") or []:
            if not isinstance(row, dict):
                continue
            item = str(row.get("itemId") or "").strip().casefold()
            provider = str(row.get("dependentOnItemId") or "").strip().casefold()
            if not item or not provider or item == provider:
                continue
            relation_type = str(row.get("relationType") or "Association")
            relations.add((provider, item, relation_type))
    return items, workspace_names, relations


def _bfs(
    start: str,
    adjacency: dict[str, set[str]],
    max_depth: int,
) -> tuple[dict[str, int], dict[str, str]]:
    distances = {start: 0}
    parents = {start: ""}
    queue: deque[str] = deque([start])
    while queue:
        current = queue.popleft()
        distance = distances[current]
        if distance >= max_depth:
            continue
        for neighbour in sorted(adjacency.get(current, ())):
            if neighbour in distances:
                continue
            distances[neighbour] = distance + 1
            parents[neighbour] = current
            queue.append(neighbour)
    return distances, parents


def build_item_lineage(
    principal: Any,
    workspace_id: str,
    item_id: str,
    *,
    item_type: str = "",
    item_name: str = "",
    workspace_name: str = "",
    direction: str = "both",
    depth: int = DEFAULT_DEPTH,
    refresh: bool = False,
    fetcher: Callable[[str, str, str], dict[str, Any]] | None = None,
    log: Log = _silent,
    max_nodes: int = MAX_NODES,
) -> dict[str, Any]:
    """Bangun graph lineage satu item dari Fabric relations (beta)."""
    workspace = str(workspace_id or "").strip()
    root_id = str(item_id or "").strip().casefold()
    if not workspace:
        raise ExtractionError("No workspace selected.")
    if not root_id:
        raise ExtractionError("No lineage item selected.")
    mode = str(direction or "both").strip().lower()
    if mode not in DIRECTIONS:
        raise ExtractionError(
            "Lineage direction must be 'both', 'upstream', or 'downstream'."
        )
    try:
        levels = max(1, min(MAX_DEPTH, int(depth)))
    except (TypeError, ValueError) as exc:
        raise ExtractionError("Lineage depth must be a number.") from exc

    directions = (
        ("downstream", "upstream") if mode == "both" else (mode,)
    )
    responses: list[dict[str, Any]] = []
    warnings: list[str] = []
    holder: dict[str, Any] = {}
    try:
        for name in directions:
            try:
                responses.append(
                    _fetch_relation_data(
                        principal,
                        workspace,
                        root_id,
                        name,
                        fetcher=fetcher,
                        client_holder=holder,
                        refresh=refresh,
                        log=log,
                    )
                )
            except Exception as exc:  # noqa: BLE001 - arah lain mungkin masih jalan
                warnings.append(f"Could not load {name} relations: {exc}")
                log(f"Lineage {name} relations failed: {exc}")
    finally:
        client = holder.get("client")
        close = getattr(client, "close", None)
        if callable(close):
            close()
    if not responses:
        detail = "; ".join(warnings) or "no relation data returned"
        raise ExtractionError(f"Could not load lineage: {detail}")

    items, workspace_names, relations = _merge_responses(responses)
    if root_id not in items:
        fallback_type = PICKER_TO_NODE_TYPE.get(
            str(item_type or "").strip().lower(), ""
        )
        items[root_id] = {
            "id": root_id,
            "type": fallback_type or str(item_type or "") or "Unknown",
            "displayName": str(item_name or root_id),
            "workspaceId": workspace,
        }
    root_item = items[root_id]
    if not root_item.get("type"):
        root_item["type"] = PICKER_TO_NODE_TYPE.get(
            str(item_type or "").strip().lower(), ""
        )
    if not root_item.get("displayName") and not root_item.get("name"):
        root_item["displayName"] = str(item_name or root_id)
    root_workspace_id = str(root_item.get("workspaceId") or workspace)
    if workspace_name:
        workspace_names.setdefault(workspace.casefold(), str(workspace_name))
    if root_workspace_id and root_workspace_id.casefold() == workspace.casefold() and workspace_name:
        workspace_names[root_workspace_id.casefold()] = str(workspace_name)

    forward: dict[str, set[str]] = {}
    reverse: dict[str, set[str]] = {}
    relation_types: dict[tuple[str, str], set[str]] = {}
    for provider, consumer, relation_type in relations:
        forward.setdefault(provider, set()).add(consumer)
        reverse.setdefault(consumer, set()).add(provider)
        relation_types.setdefault((provider, consumer), set()).add(relation_type)

    # Kumpulkan node per sisi, pilih yang paling dekat bila node muncul di
    # kedua arah (prioritas downstream seperti graph lineage lain).
    candidates: dict[str, dict[str, Any]] = {}
    order = 0
    if mode in ("both", "downstream"):
        distances, parents = _bfs(root_id, forward, levels)
        for ident, distance in distances.items():
            if ident == root_id:
                continue
            candidates[ident] = {
                "depth": distance,
                "priority": 0,
                "side": "downstream",
                "parent": parents.get(ident, ""),
                "order": order,
            }
            order += 1
    if mode in ("both", "upstream"):
        distances, parents = _bfs(root_id, reverse, levels)
        for ident, distance in distances.items():
            if ident == root_id:
                continue
            existing = candidates.get(ident)
            candidate = {
                "depth": distance,
                "priority": 1,
                "side": "upstream",
                "parent": parents.get(ident, ""),
                "order": order,
            }
            order += 1
            if existing is None or (
                candidate["depth"],
                candidate["priority"],
                candidate["order"],
            ) < (
                existing["depth"],
                existing["priority"],
                existing["order"],
            ):
                candidates[ident] = candidate

    def item_name_of(ident: str) -> str:
        item = items.get(ident) or {}
        name = str(
            item.get("displayName")
            or item.get("name")
            or (item_name if ident == root_id else "")
            or ""
        )
        if name:
            return name
        return ident if ident == root_id else f"Unavailable item {ident[:8]}"

    sorted_candidates = sorted(
        candidates.items(),
        key=lambda pair: (
            pair[1]["depth"],
            pair[1]["priority"],
            pair[1]["order"],
            item_name_of(pair[0]).casefold(),
            pair[0],
        ),
    )
    limit = max(int(max_nodes), 1)
    kept_candidates = sorted_candidates[: max(limit - 1, 0)]
    truncated = max(len(sorted_candidates) - len(kept_candidates), 0)

    root_node_type = str(root_item.get("type") or "Unknown")
    payloads: dict[str, dict[str, Any]] = {}
    columns: dict[str, int] = {root_id: 0}
    sides: dict[str, str] = {root_id: "root"}
    depths: dict[str, int] = {root_id: 0}
    parents_of: dict[str, str] = {root_id: ""}

    def payload_for(
        ident: str,
        node_type: str,
        depth_value: int,
        side: str,
        parent: str,
        edge_type: str,
    ) -> dict[str, Any]:
        item = items.get(ident) or {}
        wid = str(item.get("workspaceId") or "")
        ws_name = workspace_names.get(wid.casefold(), "")
        if not wid and ident == root_id:
            wid = root_workspace_id
            ws_name = workspace_name or ws_name
        return {
            "node_id": ident,
            "node_type": node_type,
            "node_type_label": node_type_label(node_type),
            "name": item_name_of(ident),
            "workspace_id": wid,
            "workspace_name": ws_name,
            "depth": depth_value,
            "side": side,
            "parent": parent,
            "edge_type": edge_type,
            "is_root": ident == root_id,
        }

    root_payload = payload_for(root_id, root_node_type, 0, "root", "", "")
    payloads[root_id] = root_payload

    for ident, info in kept_candidates:
        item = items.get(ident) or {}
        node_type = str(item.get("type") or "Unknown")
        parent = info["parent"]
        if info["side"] == "downstream":
            edge_kind = ",".join(
                sorted(relation_types.get((parent, ident), set()))
            )
        else:
            edge_kind = ",".join(
                sorted(relation_types.get((ident, parent), set()))
            )
        payload = payload_for(
            ident,
            node_type,
            info["depth"],
            info["side"],
            parent,
            edge_kind,
        )
        payloads[ident] = payload
        columns[ident] = info["depth"] if info["side"] == "downstream" else -info["depth"]
        sides[ident] = info["side"]
        depths[ident] = info["depth"]
        parents_of[ident] = parent

    kept_ids = set(payloads)
    edges: list[dict[str, str]] = []
    edge_seen: set[tuple[str, str, str]] = set()
    for provider, consumer, relation_type in sorted(relations):
        if provider not in kept_ids or consumer not in kept_ids:
            continue
        key = (provider, consumer, relation_type)
        if key in edge_seen:
            continue
        edge_seen.add(key)
        edges.append(
            {"source": provider, "target": consumer, "type": relation_type}
        )

    # Baris per kolom mengikuti parent (jalur terpendek), sama seperti layout
    # lineage sebelumnya; node di kolom yang sama dirapatkan di sekitar parent.
    row_of: dict[str, float] = {root_id: 0.0}
    grouped: dict[int, list[str]] = {}
    for ident, column in columns.items():
        grouped.setdefault(column, []).append(ident)
    pending_columns = sorted(
        (column for column in grouped if column != 0),
        key=lambda column: (abs(column), column < 0),
    )
    for column in pending_columns:
        node_ids = grouped[column]

        def sort_key(ident: str) -> tuple[float, str, str]:
            parent = parents_of.get(ident, "")
            return (
                row_of.get(parent, 0.0),
                item_name_of(ident).casefold(),
                ident,
            )

        node_ids.sort(key=sort_key)
        offset = (len(node_ids) - 1) / 2
        for index, ident in enumerate(node_ids):
            row_of[ident] = index - offset

    graph_nodes: list[dict[str, Any]] = []
    for ident in sorted(
        payloads,
        key=lambda current: (
            columns[current],
            row_of.get(current, 0.0),
            item_name_of(current).casefold(),
            current,
        ),
    ):
        payload = payloads[ident]
        graph_nodes.append(
            {
                "id": ident,
                "type": payload["node_type"],
                "name": payload["name"],
                "workspace": payload["workspace_name"],
                "workspace_id": payload["workspace_id"],
                "depth": depths[ident],
                "column": columns[ident],
                "row": row_of.get(ident, 0.0),
                "side": sides[ident],
                "payload": payload,
            }
        )

    upstream_count = sum(
        1 for node in graph_nodes if node["side"] == "upstream"
    )
    downstream_count = sum(
        1 for node in graph_nodes if node["side"] == "downstream"
    )
    return {
        "root": root_payload,
        "node": root_payload,
        "graph": {
            "root": root_id,
            "truncated": truncated,
            "nodes": graph_nodes,
            "edges": edges,
        },
        "direction": mode,
        "depth": levels,
        "upstream_count": upstream_count,
        "downstream_count": downstream_count,
        "truncated": truncated,
        "warnings": warnings,
        "node_types": sorted(
            {str(node["type"]) for node in graph_nodes if node.get("type")}
        ),
    }


# --------------------------------------------------------------- export CSV
CSV_FIELDS = [
    "depth",
    "side",
    "type",
    "name",
    "workspace",
    "node_id",
    "parent",
    "edge_type",
]


def write_item_lineage_csv(path: Path | str, payload: dict[str, Any]) -> Path:
    """Tulis graph lineage hasil ``build_item_lineage`` ke CSV UTF-8 BOM."""
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    graph = payload.get("graph") or {}
    nodes = graph.get("nodes") or []
    rows: list[dict[str, Any]] = []
    for node in sorted(
        nodes,
        key=lambda item: (
            int(item.get("column") or 0),
            float(item.get("row") or 0),
            str(item.get("name") or "").casefold(),
            str(item.get("id") or ""),
        ),
    ):
        details = node.get("payload") or {}
        rows.append(
            {
                "depth": node.get("depth", 0),
                "side": node.get("side") or "",
                "type": node.get("type") or "",
                "name": node.get("name") or "",
                "workspace": node.get("workspace") or "",
                "node_id": node.get("id") or "",
                "parent": details.get("parent") or "",
                "edge_type": details.get("edge_type") or "",
            }
        )
    with target.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return target


__all__ = [
    "CACHE_TTL_SECONDS",
    "CSV_FIELDS",
    "DEFAULT_DEPTH",
    "DIRECTIONS",
    "ITEM_TYPE_LABELS",
    "ITEM_TYPE_ORDER",
    "MAX_DEPTH",
    "MAX_NODES",
    "PICKER_TO_NODE_TYPE",
    "build_item_lineage",
    "clear_item_lineage_cache",
    "node_type_label",
    "picker_type_for_node",
    "workspace_items",
    "write_item_lineage_csv",
]
