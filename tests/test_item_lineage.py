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

    def build(self, *args, **kwargs):
        kwargs.setdefault("reports_fetcher", lambda _workspace: [])
        kwargs.setdefault("datasources_fetcher", lambda _workspace, _item, _kind: [])
        return build_item_lineage(*args, **kwargs)

    def test_both_directions_build_nodes_edges_and_layout(self) -> None:
        calls = []

        def fetcher(workspace_id, item_id, direction):
            calls.append((workspace_id, item_id, direction))
            return self.downstream if direction == "downstream" else self.upstream

        result = self.build(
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

        down = self.build(
            self.principal, WS, ROOT, direction="downstream", depth=1,
            fetcher=fetcher,
        )
        sides = {node["id"]: node["side"] for node in down["graph"]["nodes"]}
        self.assertNotIn(MODEL, sides)
        self.assertNotIn(DATAFLOW, sides)
        self.assertIn(DASHBOARD, sides)
        up = self.build(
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
        self.build(self.principal, WS, ROOT, **kwargs)
        self.assertEqual(calls["count"], 2)
        self.build(self.principal, WS, ROOT, **kwargs)
        self.assertEqual(calls["count"], 2)
        self.build(self.principal, WS, ROOT, refresh=True, **kwargs)
        self.assertEqual(calls["count"], 4)

    def test_single_direction_failure_returns_partial_with_warning(self) -> None:
        def fetcher(_ws, _item, direction):
            if direction == "downstream":
                raise ExtractionError("downstream denied")
            return self.upstream

        result = self.build(
            self.principal, WS, ROOT, direction="both", fetcher=fetcher
        )
        self.assertEqual(len(result["graph"]["nodes"]), 2)
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn("downstream", result["warnings"][0])

    def test_all_directions_failed_raises(self) -> None:
        def fetcher(_ws, _item, _direction):
            raise ExtractionError("HTTP 403")

        with self.assertRaises(ExtractionError) as error:
            self.build(self.principal, WS, ROOT, fetcher=fetcher)
        self.assertIn("Could not load lineage", str(error.exception))

    def test_missing_item_metadata_uses_safe_fallback_and_truncates(self) -> None:
        missing = "99999999-9999-9999-9999-999999999999"
        payload = graph_response(
            [{"id": ROOT, "type": "Report", "displayName": "Root"}],
            [(ROOT, missing)],
            [],
        )
        result = self.build(
            self.principal,
            WS,
            ROOT,
            direction="downstream",
            fetcher=lambda _w, _i, _d: payload,
        )
        node = [n for n in result["graph"]["nodes"] if n["id"] == missing][0]
        self.assertEqual(node["type"], "Unknown")
        self.assertIn("Unavailable item", node["name"])
        truncated = self.build(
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
        result = self.build(
            self.principal,
            WS,
            ROOT,
            direction="upstream",
            fetcher=lambda _w, _i, _d: self.upstream,
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = write_item_lineage_csv(Path(tmp) / "Lineage.csv", result)
            text = path.read_text(encoding="utf-8-sig")
        self.assertIn("depth,side,type,name,workspace,node_id,parent,edge_type,is_app", text)
        self.assertIn("Sales model", text)
        self.assertEqual(node_type_label("DataFlow-Gen2"), "Dataflow Gen2")
        self.assertEqual(picker_type_for_node("PaginatedReport"), "paginated_report")

    def test_app_reports_are_marked_but_kept(self) -> None:
        app_report = "abababab-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
        report_two = "bcbcbcbc-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
        payload = graph_response(
            [
                {"id": MODEL, "type": "SemanticModel", "displayName": "Model",
                 "workspaceId": WS},
                {"id": REPORT, "type": "Report", "displayName": "Sales report",
                 "workspaceId": WS},
                {"id": report_two, "type": "Report", "displayName": "Sales report",
                 "workspaceId": WS},
                {"id": app_report, "type": "Report", "displayName": "Sales report",
                 "workspaceId": WS},
            ],
            [(MODEL, REPORT), (MODEL, report_two), (MODEL, app_report)],
            [{"id": WS, "displayName": "Sales workspace"}],
        )
        app_calls = []

        def reports_fetcher(workspace_id):
            app_calls.append(workspace_id)
            return [
                {"id": REPORT, "name": "Sales report"},
                {"id": report_two, "name": "Sales report"},
                {"id": app_report, "name": "[App] Sales report"},
            ]

        result = self.build(
            self.principal,
            WS,
            MODEL,
            item_type="semantic_model",
            direction="downstream",
            depth=2,
            fetcher=lambda _w, _i, _d: payload,
            reports_fetcher=reports_fetcher,
        )
        nodes = {node["id"]: node for node in result["graph"]["nodes"]}
        self.assertEqual(len(nodes), 4)
        self.assertTrue(nodes[app_report]["is_app"])
        self.assertTrue(nodes[app_report]["payload"]["is_app"])
        self.assertEqual(nodes[app_report]["payload"]["origin"], "app")
        self.assertFalse(nodes[REPORT]["is_app"])
        self.assertEqual(nodes[REPORT]["payload"]["origin"], "workspace")
        self.assertFalse(nodes[report_two]["is_app"])
        self.assertEqual(app_calls, [WS])

    def test_app_flag_or_prefix_marks_without_lookup(self) -> None:
        prefix_report = "cdcdcdcd-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
        flag_report = "dededede-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
        payload = graph_response(
            [
                {"id": MODEL, "type": "SemanticModel", "displayName": "Model",
                 "workspaceId": WS},
                {"id": prefix_report, "type": "Report",
                 "displayName": "[App] Prefix report", "workspaceId": WS},
                {"id": flag_report, "type": "Report", "displayName": "Flag report",
                 "isApp": True, "workspaceId": WS},
            ],
            [(MODEL, prefix_report), (MODEL, flag_report)],
            [{"id": WS, "displayName": "Sales workspace"}],
        )
        result = self.build(
            self.principal,
            WS,
            MODEL,
            direction="downstream",
            fetcher=lambda _w, _i, _d: payload,
        )
        nodes = {node["id"]: node for node in result["graph"]["nodes"]}
        self.assertTrue(nodes[prefix_report]["is_app"])
        self.assertTrue(nodes[flag_report]["is_app"])
        self.assertFalse(nodes[MODEL]["is_app"])

    def test_app_report_absent_from_workspace_reports_is_marked(self) -> None:
        app_report = "efefefef-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
        payload = graph_response(
            [
                {"id": MODEL, "type": "SemanticModel", "displayName": "Model",
                 "workspaceId": WS},
                {"id": REPORT, "type": "Report", "displayName": "Sales report",
                 "workspaceId": WS},
                {"id": app_report, "type": "Report", "displayName": "Sales report",
                 "workspaceId": WS},
            ],
            [(MODEL, REPORT), (MODEL, app_report)],
            [{"id": WS, "displayName": "Sales workspace"}],
        )
        result = self.build(
            self.principal,
            WS,
            MODEL,
            direction="downstream",
            fetcher=lambda _w, _i, _d: payload,
            reports_fetcher=lambda _ws: [{"id": REPORT, "name": "Sales report"}],
        )
        nodes = {node["id"]: node for node in result["graph"]["nodes"]}
        self.assertTrue(nodes[app_report]["is_app"])
        self.assertFalse(nodes[REPORT]["is_app"])

    def test_datasource_nodes_added_upstream_and_shared(self) -> None:
        ds_sql = {
            "datasourceId": "ds-sql-1",
            "datasourceType": "Sql.Database",
            "connectionDetails": {"server": "srv", "database": "db"},
        }
        ds_share = {
            "datasourceId": "ds-share-1",
            "datasourceType": "SharePointList",
            "connectionDetails": {"sharePointSiteUrl": "https://sp/sites/x"},
        }
        shared = {
            "datasourceId": "ds-shared-9",
            "datasourceType": "Web",
            "connectionDetails": {"url": "https://api.example.com"},
        }
        upstream = graph_response(
            [
                {"id": MODEL, "type": "SemanticModel", "displayName": "Model",
                 "workspaceId": WS},
                {"id": DATAFLOW, "type": "DataFlow", "displayName": "Flow",
                 "workspaceId": WS},
            ],
            [(DATAFLOW, MODEL)],
            [{"id": WS, "displayName": "Sales workspace"}],
        )
        ds_calls = []

        def datasources_fetcher(workspace_id, item_id, kind):
            ds_calls.append((workspace_id, item_id, kind))
            if item_id == MODEL:
                return [ds_sql, ds_share, shared]
            return [shared]

        result = self.build(
            self.principal,
            WS,
            MODEL,
            item_type="semantic_model",
            direction="both",
            depth=2,
            fetcher=lambda _w, _i, _d: upstream,
            datasources_fetcher=datasources_fetcher,
        )
        nodes = {node["id"]: node for node in result["graph"]["nodes"]}
        ds_nodes = [node for node in nodes.values() if node["type"] == "Datasource"]
        self.assertEqual(len(ds_nodes), 3)
        self.assertIn(("Sql.Database", "srv", "db"), {
            (n["payload"].get("datasource_type"),
             n["payload"].get("server"),
             n["payload"].get("database"))
            for n in ds_nodes
        })
        shared_id = "datasource:ds-shared-9"
        self.assertIn(shared_id, nodes)
        self.assertEqual(nodes[shared_id]["side"], "upstream")
        self.assertEqual(nodes[shared_id]["depth"], 1)
        self.assertEqual(nodes[shared_id]["payload"]["origin"], "datasource")
        edges = {(edge["source"], edge["target"], edge["type"])
                 for edge in result["graph"]["edges"]}
        self.assertIn((shared_id, MODEL, "feeds"), edges)
        self.assertIn((shared_id, DATAFLOW, "feeds"), edges)
        self.assertIn("Datasource", result["node_types"])
        self.assertEqual(
            sorted(ds_calls),
            sorted([(WS, MODEL, "dataset"), (WS, DATAFLOW, "dataflow")]),
        )

    def test_datasource_respects_direction_and_depth(self) -> None:
        calls = []
        upstream = graph_response(
            [
                {"id": MODEL, "type": "SemanticModel", "displayName": "Model",
                 "workspaceId": WS},
                {"id": DATAFLOW, "type": "DataFlow", "displayName": "Flow",
                 "workspaceId": WS},
            ],
            [(DATAFLOW, MODEL)],
            [{"id": WS, "displayName": "Sales workspace"}],
        )

        def datasources_fetcher(workspace_id, item_id, kind):
            calls.append((item_id, kind))
            return [{
                "datasourceId": "ds-" + item_id[:4],
                "datasourceType": "Sql.Database",
                "connectionDetails": {"server": item_id[:4], "database": "db"},
            }]

        downstream_only = self.build(
            self.principal,
            WS,
            MODEL,
            direction="downstream",
            fetcher=lambda _w, _i, _d: graph_response([], [], []),
            datasources_fetcher=datasources_fetcher,
        )
        self.assertFalse(
            any(n["type"] == "Datasource" for n in downstream_only["graph"]["nodes"])
        )
        self.assertEqual(calls, [])
        depth_one = self.build(
            self.principal,
            WS,
            MODEL,
            direction="upstream",
            depth=1,
            refresh=True,
            fetcher=lambda _w, _i, _d: upstream,
            datasources_fetcher=datasources_fetcher,
        )
        self.assertEqual(calls, [(MODEL, "dataset")])
        node_types = [n["type"] for n in depth_one["graph"]["nodes"]]
        self.assertEqual(node_types.count("Datasource"), 1)

    def test_datasource_failure_adds_warning_without_failing_graph(self) -> None:
        def datasources_fetcher(_ws, _item, _kind):
            raise ExtractionError("HTTP 403 datasources")

        result = self.build(
            self.principal,
            WS,
            MODEL,
            direction="upstream",
            fetcher=lambda _w, _i, _d: graph_response(
                [{"id": MODEL, "type": "SemanticModel", "displayName": "Model",
                  "workspaceId": WS}],
                [],
                [{"id": WS, "displayName": "Sales workspace"}],
            ),
            datasources_fetcher=datasources_fetcher,
        )
        self.assertEqual(len(result["graph"]["nodes"]), 1)
        self.assertTrue(any("Could not load datasources" in w for w in result["warnings"]))


if __name__ == "__main__":
    unittest.main()
