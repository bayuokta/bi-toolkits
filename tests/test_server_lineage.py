"""Uji presenter/endpoint halaman Lineage live (tanpa jaringan)."""

from __future__ import annotations

import tempfile
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

warnings.filterwarnings(
    "ignore", message="Using `httpx` with `starlette.testclient` is deprecated"
)

from fastapi.testclient import TestClient  # noqa: E402

from server.app import create_app  # noqa: E402
from server.presenters import lineage as presenter  # noqa: E402
from server.settings_store import SettingsStore  # noqa: E402
from tests.helpers import install_workspace_directory, use_user  # noqa: E402

WORKSPACE = "11111111-2222-3333-4444-555555555555"
ITEM = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
MODEL = "99999999-bbbb-cccc-dddd-eeeeeeeeeeee"


def fake_graph() -> dict:
    root = {
        "node_id": ITEM,
        "node_type": "Report",
        "node_type_label": "Report",
        "name": "Sales report",
        "workspace_id": WORKSPACE,
        "workspace_name": "Sales workspace",
        "depth": 0,
        "side": "root",
        "parent": "",
        "edge_type": "",
        "is_root": True,
    }
    model = {
        "node_id": MODEL,
        "node_type": "SemanticModel",
        "node_type_label": "Semantic model",
        "name": "Sales model",
        "workspace_id": WORKSPACE,
        "workspace_name": "Sales workspace",
        "depth": 1,
        "side": "upstream",
        "parent": ITEM,
        "edge_type": "Association",
        "is_root": False,
    }
    return {
        "root": root,
        "node": root,
        "graph": {
            "root": ITEM,
            "truncated": 0,
            "nodes": [
                {
                    "id": ITEM,
                    "type": "Report",
                    "name": "Sales report",
                    "workspace": "Sales workspace",
                    "workspace_id": WORKSPACE,
                    "depth": 0,
                    "column": 0,
                    "row": 0.0,
                    "side": "root",
                    "payload": root,
                },
                {
                    "id": MODEL,
                    "type": "SemanticModel",
                    "name": "Sales model",
                    "workspace": "Sales workspace",
                    "workspace_id": WORKSPACE,
                    "depth": 1,
                    "column": -1,
                    "row": 0.0,
                    "side": "upstream",
                    "payload": model,
                },
            ],
            "edges": [{"source": MODEL, "target": ITEM, "type": "Association"}],
        },
        "direction": "both",
        "depth": 3,
        "upstream_count": 1,
        "downstream_count": 0,
        "truncated": 0,
        "warnings": [],
        "node_types": ["Report", "SemanticModel"],
    }


class LineageEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.web = self.root / "web"
        self.web.mkdir()
        (self.web / "index.html").write_text("ok", encoding="utf-8")
        self.store = SettingsStore(
            self.root / "settings.json", registry_reader=lambda: {}
        )
        session = use_user(self.store)
        install_workspace_directory(
            session, [{"id": WORKSPACE, "name": "Sales workspace", "type": "Workspace"}]
        )
        self.app = create_app(
            settings_store=self.store,
            web_root=self.web,
            shutdown=lambda: None,
        )
        self.client = TestClient(self.app)

    def test_state_lists_workspaces_and_item_types(self) -> None:
        response = self.client.get("/api/lineage/state")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["workspaces"][0]["id"], WORKSPACE)
        values = [row["value"] for row in data["item_types"]]
        self.assertEqual(
            values,
            ["semantic_model", "report", "paginated_report", "dashboard", "dataflow"],
        )
        self.assertEqual(data["direction"], "both")
        self.assertEqual(data["max_depth"], 15)

    def test_workspace_items_endpoint(self) -> None:
        items = [
            {"id": ITEM, "name": "Sales report", "type": "report", "type_label": "Report"},
            {"id": MODEL, "name": "Sales model", "type": "semantic_model",
             "type_label": "Semantic model"},
        ]
        with patch.object(
            presenter,
            "workspace_items",
            return_value={"items": items, "warnings": [], "counts": {}},
        ) as loader:
            response = self.client.get(
                f"/api/lineage/workspaces/{WORKSPACE}/items"
            )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["workspace"]["name"], "Sales workspace")
        self.assertEqual([row["id"] for row in data["items"]], [ITEM, MODEL])
        loader.assert_called_once()

    def test_graph_endpoint_validates_and_passes_options(self) -> None:
        with patch.object(
            presenter, "build_item_lineage", return_value=fake_graph()
        ) as builder:
            response = self.client.get(
                "/api/lineage/graph",
                params={
                    "workspace_id": WORKSPACE,
                    "item_id": ITEM,
                    "item_type": "report",
                    "item_name": "Sales report",
                    "direction": "upstream",
                    "depth": 2,
                },
            )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["graph"]["root"], ITEM)
        self.assertEqual(data["workspace"]["name"], "Sales workspace")
        kwargs = builder.call_args.kwargs
        self.assertEqual(kwargs["direction"], "upstream")
        self.assertEqual(kwargs["depth"], 2)
        self.assertEqual(kwargs["workspace_name"], "Sales workspace")
        bad = self.client.get(
            "/api/lineage/graph",
            params={"workspace_id": "not-a-guid", "item_id": ITEM},
        )
        self.assertEqual(bad.status_code, 400)

    def test_graph_endpoint_returns_error_for_unknown_workspace(self) -> None:
        response = self.client.get(
            "/api/lineage/graph",
            params={
                "workspace_id": "12345678-1234-1234-1234-123456789012",
                "item_id": ITEM,
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("Workspace was not found", response.json()["detail"])

    def test_export_csv_and_image_write_inside_outputs(self) -> None:
        with patch.object(
            presenter, "build_item_lineage", return_value=fake_graph()
        ), patch.object(presenter, "outputs_dir", return_value=self.root):
            csv_response = self.client.post(
                "/api/lineage/export",
                json={
                    "workspace_id": WORKSPACE,
                    "item_id": ITEM,
                    "direction": "both",
                    "depth": 3,
                },
            )
            image_response = self.client.post(
                "/api/lineage/image",
                json={
                    "workspace_id": WORKSPACE,
                    "item_id": ITEM,
                    "format": "svg",
                    "content": "<svg xmlns=\"http://www.w3.org/2000/svg\"></svg>",
                },
            )
        self.assertEqual(csv_response.status_code, 200)
        csv_data = csv_response.json()
        self.assertEqual(csv_data["items"], 2)
        self.assertTrue(Path(csv_data["path"]).exists())
        self.assertEqual(Path(csv_data["path"]).name, "Lineage_Sales report.csv")
        self.assertEqual(image_response.status_code, 200)
        image_data = image_response.json()
        self.assertEqual(image_data["format"], "svg")
        self.assertTrue(Path(image_data["path"]).exists())

    def test_image_rejects_invalid_content(self) -> None:
        with patch.object(presenter, "build_item_lineage", return_value=fake_graph()):
            response = self.client.post(
                "/api/lineage/image",
                json={
                    "workspace_id": WORKSPACE,
                    "item_id": ITEM,
                    "format": "svg",
                    "content": "<p>not svg</p>",
                },
            )
        self.assertEqual(response.status_code, 400)
        self.assertIn("SVG content is not valid", response.json()["detail"])


if __name__ == "__main__":
    unittest.main()
