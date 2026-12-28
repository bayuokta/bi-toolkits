"""Uji lineage item live: daftar item, graph Fabric, cache, dan CSV."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.errors import ExtractionError
from core.item_lineage import (
    build_item_lineage,
    clear_item_lineage_cache,
    node_type_label,
    picker_type_for_node,
    workspace_items,
    write_item_lineage_csv,
)
from tests.helpers import signed_in_user

WS = "11111111-1111-1111-1111-111111111111"
ROOT = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
REPORT = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
MODEL = "cccccccc-cccc-cccc-cccc-cccccccccccc"
DASHBOARD = "dddddddd-dddd-dddd-dddd-dddddddddddd"
DATAFLOW = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"


class FakeItemClient:
    def __init__(self, *, fail=None):
        self.fail = set(fail or [])
        self.closed = False

    def _maybe_fail(self, kind):
        if kind in self.fail:
            raise ExtractionError(f"{kind} endpoint failed")

    def datasets_in_group(self, workspace_id):
        self._maybe_fail("semantic models")
        return [{"id": MODEL, "name": "Sales model"}]

    def reports_in_group(self, workspace_id):
        self._maybe_fail("reports")
        return [
            {"id": REPORT, "name": "Sales report", "reportType": "PowerBIReport"},
            {
                "id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
                "name": "Sales paginated",
                "reportType": "PaginatedReport",
            },
        ]

    def dashboards_in_group(self, workspace_id):
        self._maybe_fail("dashboards")
        return [{"id": DASHBOARD, "displayName": "Sales dashboard"}]

    def dataflows_in_group(self, workspace_id):
        self._maybe_fail("dataflows")
        return [{"objectId": DATAFLOW, "name": "Sales dataflow"}]

    def close(self):
        self.closed = True


class WorkspaceItemsTests(unittest.TestCase):
    def test_lists_all_five_item_types_sorted_and_normalized(self) -> None:
        created = []

        def factory(principal):
            client = FakeItemClient()
            created.append(client)
            return client

        data = workspace_items(
            signed_in_user(), WS, client_factory=factory
        )
        self.assertEqual(created[0].closed, True)
        kinds = {item["type"] for item in data["items"]}
        self.assertEqual(
            kinds,
            {
                "semantic_model",
                "report",
                "paginated_report",
                "dashboard",
                "dataflow",
            },
        )
        self.assertEqual(data["counts"]["semantic_model"], 1)
        self.assertEqual(data["counts"]["paginated_report"], 1)
        self.assertEqual(data["counts"]["dashboard"], 1)
        self.assertEqual(data["counts"]["dataflow"], 1)
        dataflow = [item for item in data["items"] if item["type"] == "dataflow"][0]
        self.assertEqual(dataflow["id"], DATAFLOW)
        self.assertEqual(dataflow["type_label"], "Dataflow")
        paginated = [
            item for item in data["items"] if item["type"] == "paginated_report"
        ][0]
        self.assertEqual(paginated["type_label"], "Paginated report")
        self.assertEqual(data["warnings"], [])

    def test_partial_failure_keeps_other_types_with_warning(self) -> None:
        data = workspace_items(
            signed_in_user(),
            WS,
            client_factory=lambda _p: FakeItemClient(fail={"dashboards"}),
        )
        self.assertFalse(
            any(item["type"] == "dashboard" for item in data["items"])
        )
        self.assertEqual(len(data["warnings"]), 1)
        self.assertIn("dashboards", data["warnings"][0])

    def test_all_failures_raise(self) -> None:
        with self.assertRaises(ExtractionError):
            workspace_items(
                signed_in_user(),
                WS,
                client_factory=lambda _p: FakeItemClient(
                    fail={"semantic models", "reports", "dashboards", "dataflows"}
                ),
            )


def graph_response(items, relations, workspaces):
    return {
        "items": items,
        "relations": [
            {
                "itemId": consumer,
                "dependentOnItemId": provider,
                "relationType": "Association",
            }
            for provider, consumer in relations
        ],
        "workspaces": workspaces,
    }


class BuildItemLineageTests(unittest.TestCase):
    def setUp(self) -> None:
        clear_item_lineage_cache()
        self.principal = signed_in_user()
        self.items = [
            {"id": ROOT, "type": "Report", "displayName": "Sales report"},
            {"id": MODEL, "type": "SemanticModel", "displayName": "Sales model",
             "workspaceId": WS},
            {"id": ROOT, "type": "Report", "displayName": "Sales report",
             "workspaceId": WS},
        ]
        self.upstream = graph_response(
            self.items,
            [(MODEL, ROOT)],
            [{"id": WS, "displayName": "Sales workspace"}],
        )
        self.downstream = graph_response(
            [
                *self.items,
                {"id": DASHBOARD, "type": "Dashboard", "displayName": "Sales dashboard",
                 "workspaceId": WS},
                {"id": REPORT, "type": "Report", "displayName": "Child report",
                 "workspaceId": WS},
                {"id": DATAFLOW, "type": "DataFlow", "displayName": "Sales dataflow",
                 "workspaceId": "22222222-2222-2222-2222-222222222222"},
            ],
            [(ROOT, DASHBOARD), (ROOT, REPORT), (DASHBOARD, REPORT),
             (DATAFLOW, MODEL)],
            [
                {"id": WS, "displayName": "Sales workspace"},
                {"id": "22222222-2222-2222-2222-222222222222",
                 "displayName": "Data workspace"},
            ],
        )

    def tearDown(self) -> None:
        clear_item_lineage_cache()

    def test_both_directions_build_nodes_edges_and_layout(self) -> None:
        calls = []

        def fetcher(workspace_id, item_id, direction):
            calls.append((workspace_id, item_id, direction))
            return self.downstream if direction == "downstream" else self.upstream

        result = build_item_lineage(
            self.principal,
            WS,
            ROOT,
            item_type="report",
            workspace_name="Sales workspace",
            direction="both",
            depth=3,
            fetcher=fetcher,
        )
        self.assertEqual(sorted(calls), [(WS, ROOT, "downstream"), (WS, ROOT, "upstream")])
        nodes = {node["id"]: node for node in result["graph"]["nodes"]}
        self.assertEqual(nodes[ROOT]["side"], "root")
        self.assertEqual(nodes[ROOT]["column"], 0)
        self.assertEqual(nodes[MODEL]["side"], "upstream")
        self.assertEqual(nodes[MODEL]["column"], -1)
        self.assertEqual(nodes[DASHBOARD]["side"], "downstream")
        self.assertEqual(nodes[DASHBOARD]["depth"], 1)
        self.assertEqual(nodes[REPORT]["depth"], 1)
        self.assertEqual(nodes[DATAFLOW]["depth"], 2)
        self.assertEqual(result["root"]["node_type"], "Report")
        self.assertEqual(result["root"]["name"], "Sales report")
        types = {(edge["source"], edge["target"]) for edge in result["graph"]["edges"]}
        self.assertIn((MODEL, ROOT), types)
        self.assertIn((ROOT, DASHBOARD), types)
        self.assertIn((DASHBOARD, REPORT), types)
        self.assertIn((DATAFLOW, MODEL), types)
        self.assertEqual(result["upstream_count"], 2)
        self.assertEqual(result["downstream_count"], 2)

    def test_direction_and_depth_filter(self) -> None:
        def fetcher(_ws, _item, direction):
            return self.downstream if direction == "downstream" else self.upstream

        down = build_item_lineage(
            self.principal, WS, ROOT, direction="downstream", depth=1,
            fetcher=fetcher,
        )
        sides = {node["id"]: node["side"] for node in down["graph"]["nodes"]}
        self.assertNotIn(MODEL, sides)
        self.assertNotIn(DATAFLOW, sides)
        self.assertIn(DASHBOARD, sides)
        up = build_item_lineage(
            self.principal, WS, ROOT, direction="upstream", depth=1,
            fetcher=fetcher,
        )
        sides = {node["id"]: node["side"] for node in up["graph"]["nodes"]}
        self.assertEqual(sides[MODEL], "upstream")
        self.assertNotIn(DASHBOARD, sides)

    def test_cache_reused_and_refresh_forces_fetch(self) -> None:
        calls = {"count": 0}

        def fetcher(workspace_id, item_id, direction):
            calls["count"] += 1
            return self.downstream if direction == "downstream" else self.upstream

        kwargs = dict(
            item_type="report",
            direction="both",
            depth=2,
            fetcher=fetcher,
        )
        build_item_lineage(self.principal, WS, ROOT, **kwargs)
        self.assertEqual(calls["count"], 2)
        build_item_lineage(self.principal, WS, ROOT, **kwargs)
        self.assertEqual(calls["count"], 2)
        build_item_lineage(self.principal, WS, ROOT, refresh=True, **kwargs)
        self.assertEqual(calls["count"], 4)

    def test_single_direction_failure_returns_partial_with_warning(self) -> None:
        def fetcher(_ws, _item, direction):
            if direction == "downstream":
                raise ExtractionError("downstream denied")
            return self.upstream

        result = build_item_lineage(
            self.principal, WS, ROOT, direction="both", fetcher=fetcher
        )
        self.assertEqual(len(result["graph"]["nodes"]), 2)
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn("downstream", result["warnings"][0])

    def test_all_directions_failed_raises(self) -> None:
        def fetcher(_ws, _item, _direction):
            raise ExtractionError("HTTP 403")

        with self.assertRaises(ExtractionError) as error:
            build_item_lineage(self.principal, WS, ROOT, fetcher=fetcher)
        self.assertIn("Could not load lineage", str(error.exception))

    def test_missing_item_metadata_uses_safe_fallback_and_truncates(self) -> None:
        missing = "99999999-9999-9999-9999-999999999999"
        payload = graph_response(
            [{"id": ROOT, "type": "Report", "displayName": "Root"}],
            [(ROOT, missing)],
            [],
        )
        result = build_item_lineage(
            self.principal,
            WS,
            ROOT,
            direction="downstream",
            fetcher=lambda _w, _i, _d: payload,
        )
        node = [n for n in result["graph"]["nodes"] if n["id"] == missing][0]
        self.assertEqual(node["type"], "Unknown")
        self.assertIn("Unavailable item", node["name"])
        truncated = build_item_lineage(
            self.principal,
            WS,
            ROOT,
            direction="downstream",
            fetcher=lambda _w, _i, _d: payload,
            max_nodes=1,
        )
        self.assertEqual(truncated["truncated"], 1)
        self.assertEqual(len(truncated["graph"]["nodes"]), 1)

    def test_csv_export_and_type_helpers(self) -> None:
        result = build_item_lineage(
            self.principal,
            WS,
            ROOT,
            direction="upstream",
            fetcher=lambda _w, _i, _d: self.upstream,
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = write_item_lineage_csv(Path(tmp) / "Lineage.csv", result)
            text = path.read_text(encoding="utf-8-sig")
        self.assertIn("depth,side,type,name,workspace,node_id,parent,edge_type", text)
        self.assertIn("Sales model", text)
        self.assertEqual(node_type_label("DataFlow-Gen2"), "Dataflow Gen2")
        self.assertEqual(picker_type_for_node("PaginatedReport"), "paginated_report")


if __name__ == "__main__":
    unittest.main()
