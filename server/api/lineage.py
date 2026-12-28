"""Endpoint halaman Lineage: state, item workspace, graph, ekspor."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request

from ..presenters import lineage as presenter
from . import settings_of

router = APIRouter(prefix="/api/lineage", tags=["lineage"])


@router.get("/state")
def state(request: Request) -> dict[str, Any]:
    return presenter.build_state(settings_of(request))


@router.get("/workspaces/{workspace_id}/items")
def items(workspace_id: str, request: Request) -> dict[str, Any]:
    return presenter.items_payload(settings_of(request), workspace_id)


@router.get("/graph")
def graph(
    request: Request,
    workspace_id: str = Query(default=""),
    item_id: str = Query(default=""),
    item_type: str = Query(default=""),
    item_name: str = Query(default=""),
    direction: str = Query(default=presenter.DEFAULT_DIRECTION),
    depth: int = Query(default=presenter.DEFAULT_DEPTH, ge=1, le=presenter.MAX_DEPTH),
    refresh: bool = Query(default=False),
) -> dict[str, Any]:
    return presenter.graph_payload(
        settings_of(request),
        workspace_id,
        item_id,
        item_type=item_type,
        item_name=item_name,
        direction=direction,
        depth=depth,
        refresh=refresh,
    )


@router.post("/export")
def export(request: Request, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    return presenter.export_csv(settings_of(request), payload or {})


@router.post("/image")
def image(request: Request, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    return presenter.export_image(settings_of(request), payload or {})
