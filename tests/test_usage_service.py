"""Uji orkestrasi analisa semantic model (tanpa jaringan)."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from core.api import ApiError
from core.auth import ServicePrincipal
from core.column_stats import ColumnStat, FunctionStat, MeasureStat, ModelStats, TableStat
from core.errors import ExtractionError
from core.fabric_api import PBIR, DefinitionPart, ReportDefinition
from core.model import LiveModel
from core.report_usage import ReportUsage, UsageRecord
from core.analysis_snapshot import snapshot_from_connection
from core.analysis_workbook import write_workbook
from core.usage_service import (
    STATUS_BLOCKER,
    STATUS_UNKNOWN,
    STATUS_UNUSED,
    STATUS_USED,
    FORMAT_RDL,
    AnalysisResult,
    DefinitionLoader,
    DEFINITION_POLL_WAIT,
    ColumnAnalysis,
    FunctionAnalysis,
    MeasureAnalysis,
    ModelReference,
    ReportDiscovery,
    ReportEntry,
    ScanCounters,
    analyze_dataset,
    analyze_desktop,
    build_analysis,
    build_function_analyses,
    build_hierarchy_analyses,
    coverage_text,
    discover_reports,
    format_bytes,
    measure_references,
    measure_rows,
    model_references,
    model_snapshot,
    m_query_rows,
    normalize_report_format,
    output_file_name,
    relationship_dependency_counts,
    scan_reports,
    verdict,
)
from core.usage_store import (
    close_quietly,
    connect_memory,
    field_usage,
    initialize,
    report_cache,
    reports as stored_reports,
    save_columns,
    save_m_queries,
    save_measures,
    save_model_refs,
    save_report,
    save_run,
    unresolved as stored_unresolved,
)
from tests.test_report_usage import definition as make_definition
from tests.test_report_usage import legacy_parts


def column(name: str, *, size: int = 1000) -> ColumnStat:
    return ColumnStat(
        table="Sales",
        column=name,
        column_id=1,
        column_type="data",
        data_type="string",
        format_string="",
        display_folder="",
        is_hidden=False,
        is_calculated=False,
        sort_by_column="",
        expression="",
        size_data_bytes=size,
        size_hierarchy_bytes=0,
        rows=10,
    )


def stats() -> ModelStats:
    return ModelStats(
        model_name="Model",
        compatibility_level=1600,
        last_update="2026-01-01",
        columns=[column("Customer"), column("Qty", size=2000)],
        tables=[TableStat("Sales", 2, 10, 3000, 0)],
        segment_bytes=3000,
        artifact_bytes=0,
        measures=[
            MeasureStat(table="Sales", measure="Total", expression="SUM(Sales[Qty])"),
            MeasureStat(table="Sales", measure="Helper", expression="[Total] * 2"),
            MeasureStat(table="Sales", measure="Orphan", expression="1"),
        ],
        functions=[
            FunctionStat(
                name="OrphanFunction",
                function_id=99,
                expression="(x: SCALAR) => x",
            )
        ],
    )


def definition(*, prop: str = "Customer") -> ReportDefinition:
    payload = {
        "definition/pages/pages.json": {"pageOrder": ["p1"]},
        "definition/pages/p1/page.json": {"displayName": "Overview"},
        "definition/pages/p1/visuals/v1/visual.json": {
            "visual": {
                "visualType": "tableEx",
                "query": {
                    "queryState": {
                        "Values": {
                            "projections": [
                                {
                                    "field": {
                                        "Column": {
                                            "Expression": {
                                                "SourceRef": {"Entity": "Sales"}
                                            },
                                            "Property": prop,
                                        }
                                    },
                                    "queryRef": f"Sales.{prop}",
                                }
                            ]
                        }
                    }
                },
            }
        },
    }
    return ReportDefinition(
        report_format=PBIR,
        parts=tuple(
            DefinitionPart(path=path, payload=json.dumps(body).encode("utf-8"))
            for path, body in payload.items()
        ),
    )


class FormatTests(unittest.TestCase):
    def test_format_bytes(self) -> None:
        self.assertEqual(format_bytes(0), "0 B")
        self.assertEqual(format_bytes(512), "512 B")
        self.assertEqual(format_bytes(2048), "2.0 KB")
        self.assertEqual(format_bytes(20 * 1024 * 1024), "20.0 MB")
        self.assertEqual(format_bytes(None), "0 B")

    def test_output_file_name(self) -> None:
        name = output_file_name('Uji: Data / Acquisition', "77777777-3906-4e65")

        self.assertEqual(name, "Analisa_Semantic_Model_Uji Data Acquisition_77777777.xlsx")

    def test_output_file_name_defaults(self) -> None:
        self.assertEqual(
            output_file_name("", ""), "Analisa_Semantic_Model_Semantic Model_.xlsx"
        )

    def test_coverage_text_mentions_personal_and_inaccessible(self) -> None:
        text = coverage_text(
            ScanCounters(
                total=6, scanned=2, personal=2, app=1, inaccessible=1
            )
        )

        self.assertIn("2 personal skipped", text)
        self.assertIn("1 App skipped", text)
        self.assertIn("1 inaccessible", text)


class FormatNormalizationTests(unittest.TestCase):
    def test_rest_and_fabric_labels_are_equivalent(self) -> None:
        from core.fabric_api import PBIR, PBIR_LEGACY

        self.assertEqual(normalize_report_format("PBIR"), PBIR)
        self.assertEqual(normalize_report_format("pbir"), PBIR)
        self.assertEqual(normalize_report_format("PBIRLegacy"), PBIR_LEGACY)
        self.assertEqual(normalize_report_format("PBIR-Legacy"), PBIR_LEGACY)
        self.assertEqual(normalize_report_format("pbir_legacy"), PBIR_LEGACY)
        self.assertEqual(normalize_report_format("PaginatedReport"), FORMAT_RDL)
        self.assertEqual(normalize_report_format("RDL"), FORMAT_RDL)
        self.assertEqual(normalize_report_format(""), "")
        self.assertEqual(normalize_report_format(None), "")

    def test_app_report_detection_ignores_zero_width(self) -> None:
        app = ReportEntry(
            report_id="r-app",
            name="[App] Report Summary Prospect\u200b",
            workspace_id="ws",
            report_format="PBIR",
        )
        normal = ReportEntry(
            report_id="r1",
            name="Report Summary Prospect",
            workspace_id="ws",
            report_format="PBIR",
        )

        self.assertTrue(app.is_app)
        self.assertFalse(normal.is_app)

    def test_legacy_label_is_supported_rdl_is_not(self) -> None:
        legacy = ReportEntry(
            report_id="r1",
            name="Legacy",
            workspace_id="ws",
            report_format="PBIRLegacy",
        )
        rdl = ReportEntry(
            report_id="r2",
            name="Paginated",
            workspace_id="ws",
            report_format=FORMAT_RDL,
        )
        unknown = ReportEntry(
            report_id="r3", name="Unknown", workspace_id="ws", report_format=""
        )

        self.assertTrue(legacy.supported)
        self.assertFalse(rdl.supported)
        self.assertTrue(unknown.supported)


class VerdictTests(unittest.TestCase):
    def test_blocking_model_reference(self) -> None:
        refs = [ModelReference("relationship", "'T'[C]", "relasi", blocking=True)]
        status, reason = verdict(column("Customer"), refs, [], coverage_complete=True)

        self.assertEqual(status, STATUS_BLOCKER)
        self.assertIn("relationship", reason)

    def test_report_usage(self) -> None:
        records = [{"report_id": "r1"}, {"report_id": "r1"}, {"report_id": "r2"}]
        status, reason = verdict(column("Customer"), [], records, coverage_complete=True)

        self.assertEqual(status, STATUS_USED)
        self.assertIn("3 points", reason)
        self.assertIn("2 report", reason)

    def test_measure_only_usage_is_not_blocking(self) -> None:
        refs = [ModelReference("measure", "'Sales'[Total]", "measure", blocking=False)]
        status, _reason = verdict(column("Qty"), refs, [], coverage_complete=True)

        self.assertEqual(status, STATUS_USED)

    def test_incomplete_coverage_never_says_unused(self) -> None:
        status, reason = verdict(column("Customer"), [], [], coverage_complete=False)

        self.assertEqual(status, STATUS_UNKNOWN)
        self.assertIn("coverage", reason)

    def test_clean_column_is_unused(self) -> None:
        status, _reason = verdict(column("Customer"), [], [], coverage_complete=True)

        self.assertEqual(status, STATUS_UNUSED)


class DiscoverReportsTests(unittest.TestCase):
    DATASET = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    WS = "11111111-2222-3333-4444-555555555555"

    def payload(self):
        others = "99999999-8888-7777-6666-555555555555"
        return {
            "items": [
                {"id": "r1", "displayName": "Report A", "type": "Report", "workspaceId": self.WS},
                {"id": "r2", "displayName": "Paginated", "type": "PaginatedReport", "workspaceId": self.WS},
                {"id": "r3", "displayName": "Other WS", "type": "Report", "workspaceId": others},
                {"id": "m1", "displayName": "Model", "type": "Model", "workspaceId": self.WS},
                {"id": "r-unrelated", "displayName": "No relation", "type": "Report", "workspaceId": self.WS},
            ],
            "relations": [
                {"itemId": "r1", "dependentOnItemId": self.DATASET},
                {"itemId": "r2", "dependentOnItemId": self.DATASET},
                {"itemId": "r3", "dependentOnItemId": self.DATASET},
                {"itemId": "m1", "dependentOnItemId": self.DATASET},
                {"itemId": "r-unrelated", "dependentOnItemId": "other-dataset"},
            ],
            "workspaces": [
                {"id": self.WS, "displayName": "Workspace A"},
                {"id": others, "displayName": "Workspace B"},
            ],
        }

    def test_fabric_downstream_parses_direct_reports(self) -> None:
        principal = ServicePrincipal.from_values("t", "c", "s")
        discovery = discover_reports(
            principal,
            dataset_id=self.DATASET,
            workspace_id=self.WS,
            relations_fetcher=lambda _ws, _ds: self.payload(),
        )

        self.assertIsInstance(discovery, ReportDiscovery)
        self.assertEqual(discovery.method, "fabric-downstream")
        self.assertTrue(discovery.complete)
        self.assertEqual([e.report_id for e in discovery.entries], ["r3", "r2", "r1"])
        by_id = {e.report_id: e for e in discovery.entries}
        self.assertEqual(by_id["r1"].workspace_name, "Workspace A")
        self.assertEqual(by_id["r3"].workspace_name, "Workspace B")
        self.assertEqual(by_id["r2"].report_format, FORMAT_RDL)
        self.assertFalse(by_id["r2"].supported)
        self.assertNotIn("m1", by_id)
        self.assertNotIn("r-unrelated", by_id)

    def test_fabric_downstream_marks_app_duplicate_from_member_rest(self) -> None:
        principal = ServicePrincipal.from_values("t", "c", "s")
        app_id = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
        normal_id = "cccccccc-cccc-cccc-cccc-cccccccccccc"
        payload = {
            "items": [
                {"id": normal_id, "displayName": "Monitoring Part Sales to AHASS",
                 "type": "Report", "workspaceId": self.WS},
                {"id": app_id, "displayName": "Monitoring Part Sales to AHASS",
                 "type": "Report", "workspaceId": self.WS},
            ],
            "relations": [
                {"itemId": normal_id, "dependentOnItemId": self.DATASET},
                {"itemId": app_id, "dependentOnItemId": self.DATASET},
            ],
            "workspaces": [{"id": self.WS, "displayName": "Workspace A"}],
        }
        calls = []

        def reports_fetcher(workspace_id):
            calls.append(workspace_id)
            return [
                {"id": normal_id, "name": "Monitoring Part Sales to AHASS"},
                {"id": app_id, "name": "[App] Monitoring Part Sales to AHASS"},
            ]

        discovery = discover_reports(
            principal,
            dataset_id=self.DATASET,
            workspace_id=self.WS,
            relations_fetcher=lambda _ws, _ds: payload,
            reports_fetcher=reports_fetcher,
        )
        by_id = {entry.report_id: entry for entry in discovery.entries}
        self.assertTrue(by_id[app_id].is_app)
        self.assertTrue(by_id[app_id].app)
        self.assertFalse(by_id[normal_id].is_app)
        self.assertEqual(calls, [self.WS])
        self.assertTrue(discovery.complete)

    def test_fabric_downstream_marks_app_absent_from_member_rest(self) -> None:
        principal = ServicePrincipal.from_values("t", "c", "s")
        app_id = "dddddddd-dddd-dddd-dddd-dddddddddddd"
        normal_id = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
        payload = {
            "items": [
                {"id": normal_id, "displayName": "Monitoring Sales In MD",
                 "type": "Report", "workspaceId": self.WS},
                {"id": app_id, "displayName": "Monitoring Sales In MD",
                 "type": "Report", "workspaceId": self.WS},
            ],
            "relations": [
                {"itemId": normal_id, "dependentOnItemId": self.DATASET},
                {"itemId": app_id, "dependentOnItemId": self.DATASET},
            ],
            "workspaces": [{"id": self.WS, "displayName": "Workspace A"}],
        }
        discovery = discover_reports(
            principal,
            dataset_id=self.DATASET,
            workspace_id=self.WS,
            relations_fetcher=lambda _ws, _ds: payload,
            reports_fetcher=lambda _ws: [
                {"id": normal_id, "name": "Monitoring Sales In MD"}
            ],
        )
        by_id = {entry.report_id: entry for entry in discovery.entries}
        self.assertTrue(by_id[app_id].is_app)
        self.assertFalse(by_id[normal_id].is_app)

    def test_fabric_downstream_marks_app_flag_without_member_lookup(self) -> None:
        principal = ServicePrincipal.from_values("t", "c", "s")
        app_id = "ffffffff-ffff-ffff-ffff-ffffffffffff"
        normal_id = "abababab-abab-abab-abab-abababababab"
        payload = {
            "items": [
                {"id": normal_id, "displayName": "Sales report",
                 "type": "Report", "workspaceId": self.WS},
                {"id": app_id, "displayName": "Sales report",
                 "type": "Report", "workspaceId": self.WS, "isApp": True},
            ],
            "relations": [
                {"itemId": normal_id, "dependentOnItemId": self.DATASET},
                {"itemId": app_id, "dependentOnItemId": self.DATASET},
            ],
            "workspaces": [{"id": self.WS, "displayName": "Workspace A"}],
        }

        def unexpected(_workspace_id):
            raise AssertionError("member REST lookup should be skipped")

        discovery = discover_reports(
            principal,
            dataset_id=self.DATASET,
            workspace_id=self.WS,
            relations_fetcher=lambda _ws, _ds: payload,
            reports_fetcher=unexpected,
        )
        by_id = {entry.report_id: entry for entry in discovery.entries}
        self.assertTrue(by_id[app_id].is_app)
        self.assertFalse(by_id[normal_id].is_app)

    def test_fabric_downstream_can_limit_to_model_workspace(self) -> None:
        principal = ServicePrincipal.from_values("t", "c", "s")
        discovery = discover_reports(
            principal,
            dataset_id=self.DATASET,
            workspace_id=self.WS,
            include_other_workspaces=False,
            relations_fetcher=lambda _ws, _ds: self.payload(),
        )
        self.assertEqual(sorted(e.report_id for e in discovery.entries), ["r1", "r2"])

    def test_fabric_downstream_failure_marks_incomplete(self) -> None:
        principal = ServicePrincipal.from_values("t", "c", "s")

        def failing(_ws: str, _ds: str):
            raise ApiError("GET relations/downstream gagal (HTTP 403)", status_code=403)

        discovery = discover_reports(
            principal,
            dataset_id=self.DATASET,
            workspace_id=self.WS,
            relations_fetcher=failing,
        )
        self.assertEqual(discovery.entries, [])
        self.assertEqual(discovery.method, "fabric-downstream")
        self.assertFalse(discovery.complete)
        self.assertTrue(any("failed" in note for note in discovery.notes))


class ScanReportsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = connect_memory()
        self.addCleanup(lambda: close_quietly(self.conn))
        self.entries = [
            ReportEntry(
                report_id="r1",
                name="Report A",
                workspace_id="ws",
                report_format="PBIR",
                modified_at="2026-01-01T00:00:00Z",
            )
        ]

    def scan(self, entries=None, loader=None, **kwargs):
        return scan_reports(
            self.conn,
            self.entries if entries is None else entries,
            dataset_id="ds",
            table_names=["Sales"],
            definition_loader=loader or (lambda _entry: definition()),
            **kwargs,
        )

    def test_first_scan_then_cache(self) -> None:
        first = self.scan()
        second = self.scan()

        self.assertEqual((first.scanned, first.skipped), (1, 0))
        self.assertEqual((second.scanned, second.skipped), (0, 1))

    def test_modified_at_does_not_invalidate_session_cache(self) -> None:
        self.scan()
        changed = [
            ReportEntry(
                report_id="r1",
                name="Report A",
                workspace_id="ws",
                report_format="PBIR",
                modified_at="2026-02-02T00:00:00Z",
            )
        ]

        counters = self.scan(entries=changed)

        self.assertEqual(counters.scanned, 0)
        self.assertEqual(counters.skipped, 1)

    def test_refresh_forces_rescan(self) -> None:
        self.scan()
        counters = self.scan(refresh=True)

        self.assertEqual(counters.scanned, 1)

    def test_legacy_report_label_is_scanned(self) -> None:
        from core.fabric_api import PBIR_LEGACY

        entries = [
            ReportEntry(
                report_id="r-legacy",
                name="Legacy Report",
                workspace_id="ws",
                report_format="PBIRLegacy",
                modified_at="2026-01-01T00:00:00Z",
            )
        ]

        counters = self.scan(
            entries=entries,
            loader=lambda _entry: make_definition(PBIR_LEGACY, legacy_parts()),
        )

        self.assertEqual(counters.scanned, 1)
        self.assertEqual(counters.unsupported, 0)
        self.assertEqual(counters.failed, 0)
        rows = field_usage(self.conn, "ds")
        self.assertIn("Customer", {row["field_name"] for row in rows})

    def test_workspace_name_is_stored_without_personal_filter(self) -> None:
        entries = [
            ReportEntry(
                report_id="r-personal",
                name="My Report",
                workspace_id="pws",
                report_format="PBIR",
                modified_at="2026-01-01T00:00:00Z",
                workspace_name="PersonalWorkspace User",
            )
        ]

        counters = self.scan(entries=entries)

        self.assertEqual(counters.scanned, 1)
        self.assertEqual(counters.personal, 0)
        self.assertEqual(stored_reports(self.conn, "ds")[0]["workspace_name"], "PersonalWorkspace User")

    def test_app_flag_without_prefix_is_skipped(self) -> None:
        entries = [
            ReportEntry(
                report_id="r-app-flag",
                name="Sales report",
                workspace_id="ws",
                report_format="PBIR",
                app=True,
            )
        ]
        calls = []
        counters = self.scan(entries=entries, loader=lambda e: calls.append(e.report_id))
        self.assertEqual(calls, [])
        self.assertEqual(counters.app, 1)
        self.assertEqual(counters.total, 1)
        self.assertEqual(report_cache(self.conn, "ds")["r-app-flag"]["status"], "app")

    def test_app_report_is_skipped(self) -> None:
        calls: list[str] = []
        entries = [
            ReportEntry(
                report_id="r-app",
                name="[App] Report Summary Prospect\u200b",
                workspace_id="ws",
                report_format="PBIR",
                modified_at="2026-01-01T00:00:00Z",
            )
        ]

        counters = self.scan(entries=entries, loader=lambda e: calls.append(e.report_id))

        self.assertEqual(counters.app, 1)
        self.assertEqual(counters.scanned, 0)
        self.assertEqual(calls, [])
        from core.usage_store import report_cache

        self.assertEqual(report_cache(self.conn, "ds")["r-app"]["status"], "app")

    def test_inaccessible_report_is_cached_for_a_day(self) -> None:
        def failing(_entry):
            raise ApiError("404 not found", status_code=404)

        first = self.scan(loader=failing)
        self.assertEqual(first.inaccessible, 1)
        self.assertEqual(first.failed, 0)

        calls: list[str] = []
        second = self.scan(loader=lambda e: calls.append(e.report_id))
        self.assertEqual(second.inaccessible, 1)
        self.assertEqual(second.scanned, 0)
        self.assertEqual(calls, [])

        refreshed = self.scan(refresh=True)
        self.assertEqual(refreshed.scanned, 1)

    def test_other_api_error_is_failed_not_inaccessible(self) -> None:
        def failing(_entry):
            raise ApiError("500 server error", status_code=500)

        counters = self.scan(loader=failing)

        self.assertEqual(counters.failed, 1)
        self.assertEqual(counters.inaccessible, 0)

    def test_unresolved_fields_are_stored(self) -> None:
        payload = {
            "definition/pages/pages.json": {"pageOrder": ["p1"]},
            "definition/pages/p1/page.json": {"displayName": "Page 1"},
            "definition/pages/p1/visuals/v1/visual.json": {
                "visual": {
                    "visualType": "tableEx",
                    "query": {
                        "queryState": {
                            "Values": {
                                "projections": [
                                    {
                                        "field": {
                                            "Column": {
                                                "Expression": {
                                                    "SourceRef": {"Entity": "Sales"}
                                                },
                                                "Property": "Customer",
                                            }
                                        },
                                        "queryRef": "Sales.Customer",
                                    },
                                    {"field": {}, "queryRef": "tanpa-titik"},
                                ]
                            }
                        }
                    },
                }
            },
        }
        definition = ReportDefinition(
            report_format=PBIR,
            parts=tuple(
                DefinitionPart(path=path, payload=json.dumps(body).encode("utf-8"))
                for path, body in payload.items()
            ),
        )

        counters = self.scan(loader=lambda _entry: definition)

        self.assertEqual(counters.unresolved, 1)
        self.assertFalse(counters.complete)
        rows = stored_unresolved(self.conn, "ds")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["query_ref"], "tanpa-titik")
        self.assertEqual(rows[0]["visual_title"].startswith("(untitled)"), True)

    def test_rdl_report_is_skipped_without_download(self) -> None:
        calls: list[str] = []
        entries = [
            ReportEntry(
                report_id="r-rdl",
                name="Paginated",
                workspace_id="ws",
                report_format=FORMAT_RDL,
            )
        ]

        counters = self.scan(
            entries=entries, loader=lambda entry: calls.append(entry.report_id)
        )

        self.assertEqual(counters.unsupported, 1)
        self.assertEqual(counters.scanned, 0)
        self.assertEqual(calls, [])

    def test_unknown_definition_format_is_failed(self) -> None:
        from core.fabric_api import ReportDefinition

        entries = [
            ReportEntry(
                report_id="r-unknown",
                name="Unknown",
                workspace_id="ws",
                report_format="",
                modified_at="2026-01-01T00:00:00Z",
            )
        ]

        counters = self.scan(
            entries=entries,
            loader=lambda _entry: ReportDefinition(
                report_format="unknown", parts=()
            ),
        )

        self.assertEqual(counters.failed, 1)
        self.assertEqual(counters.scanned, 0)

    def test_unsupported_format_is_counted(self) -> None:
        entries = [
            ReportEntry(
                report_id="r2",
                name="Paginated",
                workspace_id="ws",
                report_format="RDL",
            )
        ]
        counters = self.scan(entries=entries, loader=lambda _entry: definition())

        self.assertEqual(counters.unsupported, 1)
        self.assertEqual(counters.scanned, 0)

    def test_failure_is_recorded_and_retried(self) -> None:
        def failing(_entry):
            raise ExtractionError("report tidak bisa diunduh")

        counters = self.scan(loader=failing)

        self.assertEqual(counters.failed, 1)
        self.assertEqual(counters.scanned, 0)
        counters = self.scan()
        self.assertEqual(counters.scanned, 1)

    def test_max_reports_marks_coverage_incomplete(self) -> None:
        entries = [
            ReportEntry(
                report_id=f"r{index}",
                name=f"Report {index}",
                workspace_id="ws",
                report_format="PBIR",
                modified_at="2026-01-01T00:00:00Z",
            )
            for index in range(3)
        ]

        counters = self.scan(entries=entries, max_reports=1)

        self.assertEqual(counters.scanned, 1)
        self.assertEqual(counters.incomplete, 2)
        self.assertFalse(counters.complete)

    def test_should_stop_cancels_between_reports(self) -> None:
        entries = self.entries + [
            ReportEntry(
                report_id="r2",
                name="Report B",
                workspace_id="ws",
                report_format="PBIR",
                modified_at="2026-01-01T00:00:00Z",
            )
        ]
        counters = self.scan(entries=entries, should_stop=lambda: True)

        self.assertTrue(counters.cancelled)
        self.assertEqual(counters.scanned, 0)

    def test_report_no_longer_present_is_inactive(self) -> None:
        self.scan()
        counters = self.scan(entries=[], loader=lambda _entry: definition())

        self.assertEqual(counters.total, 0)

    def _many(self, count: int = 6) -> list[ReportEntry]:
        return [
            ReportEntry(
                report_id=f"r{index}",
                name=f"Report {index}",
                workspace_id="ws",
                report_format="PBIR",
                modified_at="2026-01-01T00:00:00Z",
            )
            for index in range(1, count + 1)
        ]

    def test_parallel_scan_matches_serial_result(self) -> None:
        entries = self._many()
        calls: list[str] = []

        def loader(entry: ReportEntry) -> ReportDefinition:
            calls.append(entry.report_id)
            time.sleep(0.002)
            return definition(prop="Customer")

        serial = self.scan(entries=entries, loader=loader, scan_workers=1)
        serial_usage = field_usage(self.conn, "ds")
        serial_reports = stored_reports(self.conn, "ds")
        self.assertEqual(serial.scanned, len(entries))

        for table in ("usage_field", "usage_report", "usage_page"):
            self.conn.execute(f"DELETE FROM {table}")
        self.conn.commit()
        calls.clear()

        parallel = self.scan(entries=entries, loader=loader, scan_workers=3)
        self.assertEqual(parallel.scanned, len(entries))
        self.assertEqual(parallel.failed, 0)
        self.assertEqual(parallel.workers, 3)
        self.assertEqual(sorted(calls), sorted(entry.report_id for entry in entries))
        self.assertGreater(parallel.fetch_ms, 0)

        def without_stamp(rows: list[dict]) -> list[dict]:
            return [
                {key: value for key, value in row.items() if key != "scanned_at"}
                for row in rows
            ]

        self.assertEqual(field_usage(self.conn, "ds"), serial_usage)
        self.assertEqual(
            without_stamp(stored_reports(self.conn, "ds")),
            without_stamp(serial_reports),
        )

    def test_worker_count_is_clamped_and_budget_limits_prefetch(self) -> None:
        self.assertEqual(self.scan(scan_workers=9).workers, 4)
        self.assertEqual(self.scan(scan_workers=0).workers, 1)
        self.conn.execute("DELETE FROM usage_report")
        self.conn.commit()
        calls: list[str] = []

        def loader(entry: ReportEntry) -> ReportDefinition:
            calls.append(entry.report_id)
            return definition()

        counters = self.scan(
            entries=self._many(4), loader=loader, max_reports=2, scan_workers=4
        )
        self.assertEqual(counters.workers, 4)
        self.assertEqual(counters.scanned, 2)
        self.assertEqual(len(calls), 2)
        self.assertEqual(counters.incomplete, 2)

    def test_report_cache_is_not_prefetched(self) -> None:
        entries = self._many(3)
        calls: list[str] = []

        def loader(entry: ReportEntry) -> ReportDefinition:
            calls.append(entry.report_id)
            return definition()

        self.scan(entries=entries, loader=loader, scan_workers=1)
        calls.clear()
        counters = self.scan(entries=entries, loader=loader, scan_workers=3)

        self.assertEqual(counters.skipped, len(entries))
        self.assertEqual(calls, [])


class DefinitionLoaderTests(unittest.TestCase):
    def test_reuses_one_client_per_thread_and_closes(self) -> None:
        entry = ReportEntry(
            report_id="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            name="Report A",
            workspace_id="11111111-2222-3333-4444-555555555555",
            report_format="PBIR",
            modified_at="2026-01-01T00:00:00Z",
        )
        with patch("core.analysis_scan.FabricReportClient") as client_cls, patch(
            "core.analysis_scan.fabric_provider", return_value=object()
        ):
            client = client_cls.return_value
            client.get_report_definition.return_value = definition()
            loader = DefinitionLoader(None)  # type: ignore[arg-type]
            try:
                loader(entry)
                loader(entry)
            finally:
                loader.close()

        self.assertEqual(client_cls.call_count, 1)
        self.assertEqual(
            client_cls.call_args.kwargs["poll_wait"], DEFINITION_POLL_WAIT
        )
        self.assertEqual(client.get_report_definition.call_count, 2)
        client.close.assert_called_once()


class BuildAnalysisTests(unittest.TestCase):
    def test_usage_rows_are_grouped_case_insensitively(self) -> None:
        usage_rows = [
            {
                "report_id": "r1",
                "report_name": "Report A",
                "report_workspace": "ws",
                "table_name": "sales",
                "field_name": "customer",
                "usage_kind": "field",
                "field_kind": "Column",
                "page_name": "Overview",
                "visual_title": "List",
                "detail": "Values",
            }
        ]
        result = build_analysis(
            stats=stats(),
            usage_rows=usage_rows,
            model_refs={},
            reports=[],
            dataset_id="ds",
            dataset_name="Uji",
            workspace_id="ws",
            workspace_name="Contoh",
            method="admin",
            report_total=1,
            report_scanned=1,
            report_skipped=0,
            report_failed=0,
            coverage_complete=True,
            coverage="1 report",
        )

        customer = next(c for c in result.columns if c.column.column == "Customer")
        qty = next(c for c in result.columns if c.column.column == "Qty")
        self.assertEqual(customer.status, STATUS_USED)
        self.assertEqual(customer.report_count, 1)
        self.assertEqual(qty.status, STATUS_UNUSED)
        self.assertEqual(result.unused_bytes, 2000)

    def test_report_level_measure_rows_and_model_refs(self) -> None:
        usage_rows = [
            {
                "report_id": "r1",
                "report_name": "Report A",
                "report_workspace": "ws",
                "table_name": "Sales",
                "field_name": "Testing2",
                "usage_kind": "field",
                "field_kind": "Measure",
                "page_name": "Overview",
                "visual_title": "List",
                "visual_type": "tableEx",
                "detail": "Values",
                "is_report_measure": 1,
            },
            {
                "report_id": "r1",
                "report_name": "Report A",
                "report_workspace": "ws",
                "table_name": "Sales",
                "field_name": "Testing2",
                "usage_kind": "filter-visual",
                "field_kind": "Measure",
                "page_name": "Overview",
                "visual_title": "List",
                "visual_type": "tableEx",
                "detail": "Advanced",
                "is_report_measure": 1,
            },
        ]
        definitions = [
            {
                "report_id": "r1",
                "report_name": "Report A",
                "workspace_id": "ws",
                "entity": "Sales",
                "measure_name": "Testing1",
                "expression": "SUM(Sales[Qty])",
                "data_type": "Double",
            },
            {
                "report_id": "r1",
                "report_name": "Report A",
                "workspace_id": "ws",
                "entity": "Sales",
                "measure_name": "Testing2",
                "expression": "SUM(Sales[Qty]) + [Total]",
                "data_type": "Double",
                "format_string": "General Number",
                "display_folder": "QA",
            },
        ]
        result = build_analysis(
            stats=stats(),
            usage_rows=usage_rows,
            model_refs={},
            reports=[],
            dataset_id="ds",
            dataset_name="Uji",
            workspace_id="ws",
            workspace_name="Contoh",
            method="admin",
            report_total=1,
            report_scanned=1,
            report_skipped=0,
            report_failed=0,
            coverage_complete=True,
            coverage="1 report",
            report_measures=definitions,
        )

        rows = {item.name: item for item in result.report_measures}
        self.assertEqual(rows["Testing1"].status, STATUS_UNUSED)
        self.assertEqual(rows["Testing2"].status, STATUS_USED)
        self.assertEqual(rows["Testing2"].use_count, 2)
        self.assertEqual(rows["Testing2"].format_string, "General Number")
        self.assertEqual(rows["Testing2"].display_folder, "QA")
        qty = next(
            column for column in result.columns if column.column.column == "Qty"
        )
        self.assertEqual(qty.status, STATUS_BLOCKER)
        total = next(
            measure
            for measure in result.measures
            if measure.measure.measure == "Total"
        )
        self.assertEqual(total.status, STATUS_BLOCKER)

    def test_unresolved_coverage_downgrades_unused(self) -> None:
        result = build_analysis(
            stats=stats(),
            usage_rows=[],
            model_refs={},
            reports=[],
            dataset_id="ds",
            dataset_name="Uji",
            workspace_id="ws",
            workspace_name="Contoh",
            method="admin",
            report_total=1,
            report_scanned=0,
            report_skipped=0,
            report_failed=1,
            coverage_complete=False,
            coverage="1 report gagal",
        )

        self.assertEqual(result.status_counts, {STATUS_UNKNOWN: 2})
        self.assertEqual(result.unused_bytes, 0)


def measure_usage(name: str, kind: str = "Measure") -> dict:
    return {
        "report_id": "r1",
        "report_name": "Report A",
        "report_workspace": "ws",
        "table_name": "Sales",
        "field_name": name,
        "usage_kind": "field",
        "field_kind": kind,
        "page_name": "Overview",
        "visual_title": "List",
        "visual_type": "tableEx",
        "detail": "Values",
    }


class MeasureAnalysisTests(unittest.TestCase):
    def analyse(self, usage_rows, measure_refs=None, *, complete=True):
        return build_analysis(
            stats=stats(),
            usage_rows=usage_rows,
            model_refs={},
            reports=[],
            dataset_id="ds",
            dataset_name="Uji",
            workspace_id="ws",
            workspace_name="Contoh",
            method="admin",
            report_total=1,
            report_scanned=1,
            report_skipped=0,
            report_failed=0,
            coverage_complete=complete,
            coverage="1 report",
            measure_refs=measure_refs or {},
        )

    def by_name(self, result):
        return {item.measure.measure: item for item in result.measures}

    def test_direct_measure_usage_and_unused(self) -> None:
        result = self.analyse([measure_usage("Total")])
        measures = self.by_name(result)

        self.assertEqual(measures["Total"].status, STATUS_USED)
        self.assertEqual(measures["Total"].report_count, 1)
        self.assertEqual(measures["Orphan"].status, STATUS_UNUSED)
        self.assertEqual(result.measure_status_counts[STATUS_USED], 1)

    def test_measure_used_indirectly_by_used_measure(self) -> None:
        refs = {
            ("sales", "helper"): [
                ModelReference(
                    "measure",
                    "'Sales'[Total]",
                    "used by measure",
                    blocking=False,
                    source_table="Sales",
                    source_measure="Total",
                )
            ]
        }
        result = self.analyse([measure_usage("Total")], refs)
        helper = self.by_name(result)["Helper"]

        self.assertEqual(helper.status, STATUS_USED)
        self.assertIn("indirectly", helper.reason)
        self.assertTrue(helper.indirect)

    def test_measure_referenced_only_by_unused_measure(self) -> None:
        refs = {
            ("sales", "orphan"): [
                ModelReference(
                    "measure",
                    "'Sales'[Helper]",
                    "used by measure",
                    blocking=False,
                    source_table="Sales",
                    source_measure="Helper",
                )
            ]
        }
        result = self.analyse([], refs)
        orphan = self.by_name(result)["Orphan"]

        self.assertEqual(orphan.status, STATUS_UNUSED)
        self.assertIn("unused measures", orphan.reason)

    def test_calculation_item_keeps_measure(self) -> None:
        refs = {
            ("sales", "orphan"): [
                ModelReference("calculation item", "calc 'X'", "calc 'X'")
            ]
        }
        result = self.analyse([], refs)
        orphan = self.by_name(result)["Orphan"]

        self.assertEqual(orphan.status, STATUS_BLOCKER)
        self.assertIn("calculation item", orphan.reason)

    def test_incomplete_coverage_downgrades_measures(self) -> None:
        result = self.analyse([], complete=False)

        self.assertEqual(result.measure_status_counts, {STATUS_UNKNOWN: 3})

    def test_arithmetic_fallback_matches_measure_name(self) -> None:
        row = measure_usage("Total, ScopedEval(Sales.Total, [])", "Arithmetic")
        row["table_name"] = "Divide(Sales"
        result = self.analyse([row])
        total = self.by_name(result)["Total"]

        self.assertEqual(total.status, STATUS_USED)

    def test_ambiguous_measure_name_is_not_guessed(self) -> None:
        from dataclasses import replace

        from core.column_stats import MeasureStat

        model = replace(
            stats(),
            measures=[
                MeasureStat(table="Sales", measure="Total", expression="1"),
                MeasureStat(table="Budget", measure="Total", expression="1"),
            ],
        )
        row = measure_usage("Total, ScopedEval(Budget.Total, [])", "Arithmetic")
        row["table_name"] = "Divide(Budget"
        result = build_analysis(
            stats=model,
            usage_rows=[row],
            model_refs={},
            reports=[],
            dataset_id="ds",
            dataset_name="Uji",
            workspace_id="ws",
            workspace_name="Contoh",
            method="admin",
            report_total=1,
            report_scanned=1,
            report_skipped=0,
            report_failed=0,
            coverage_complete=True,
            coverage="1 report",
            measure_refs={},
        )

        self.assertEqual([item.report_count for item in result.measures], [0, 0])

    def test_arithmetic_uses_table_when_name_is_duplicated(self) -> None:
        from dataclasses import replace

        from core.column_stats import MeasureStat

        model = replace(
            stats(),
            measures=[
                MeasureStat(table="Sales", measure="Total", expression="1"),
                MeasureStat(table="Budget", measure="Total", expression="1"),
            ],
        )
        row = measure_usage("Total", "Arithmetic")
        row["table_name"] = "Budget"
        result = build_analysis(
            stats=model,
            usage_rows=[row],
            model_refs={},
            reports=[],
            dataset_id="ds",
            dataset_name="Uji",
            workspace_id="ws",
            workspace_name="Contoh",
            method="admin",
            report_total=1,
            report_scanned=1,
            report_skipped=0,
            report_failed=0,
            coverage_complete=True,
            coverage="1 report",
            measure_refs={},
        )
        by_key = {(item.measure.table, item.measure.measure): item for item in result.measures}

        self.assertEqual(by_key[("Budget", "Total")].report_count, 1)
        self.assertEqual(by_key[("Sales", "Total")].report_count, 0)

    def test_arithmetic_column_is_not_borrowed_by_measure(self) -> None:
        from dataclasses import replace

        from core.column_stats import MeasureStat

        model = replace(
            stats(),
            measures=[
                MeasureStat(table="Other", measure="Customer", expression="1"),
            ],
        )
        row = measure_usage("Customer", "Arithmetic")
        result = build_analysis(
            stats=model,
            usage_rows=[row],
            model_refs={},
            reports=[],
            dataset_id="ds",
            dataset_name="Uji",
            workspace_id="ws",
            workspace_name="Contoh",
            method="admin",
            report_total=1,
            report_scanned=1,
            report_skipped=0,
            report_failed=0,
            coverage_complete=True,
            coverage="1 report",
            measure_refs={},
        )

        self.assertEqual(result.measures[0].report_count, 0)

    def test_hierarchy_levels_are_grouped_per_visual(self) -> None:
        rows = [
            {
                "report_id": "r1",
                "page_id": "p1",
                "visual_id": "v1",
                "usage_kind": "field",
                "field_kind": "HierarchyLevel",
                "table_name": "Dim",
                "field_name": "Calendar.Year",
            },
            {
                "report_id": "r1",
                "page_id": "p1",
                "visual_id": "v1",
                "usage_kind": "field",
                "field_kind": "HierarchyLevel",
                "table_name": "Dim",
                "field_name": "Calendar.Month",
            },
            {
                "report_id": "r1",
                "page_id": "p1",
                "visual_id": "v2",
                "usage_kind": "field",
                "field_kind": "HierarchyLevel",
                "table_name": "Dim",
                "field_name": "Calendar.Day",
            },
            {
                "report_id": "r1",
                "page_id": "p1",
                "visual_id": "v1",
                "usage_kind": "sort",
                "field_kind": "HierarchyLevel",
                "table_name": "Dim",
                "field_name": "Calendar.Month",
            },
            {
                "report_id": "r1",
                "page_id": "p1",
                "visual_id": "v1",
                "usage_kind": "filter-visual",
                "field_kind": "HierarchyLevel",
                "table_name": "Dim",
                "field_name": "Calendar.Year",
                "detail": "Advanced · 11111111111111111111",
            },
            {
                "report_id": "r1",
                "page_id": "p1",
                "visual_id": "v1",
                "usage_kind": "filter-visual",
                "field_kind": "HierarchyLevel",
                "table_name": "Dim",
                "field_name": "Calendar.Month",
                "detail": "Categorical · 22222222222222222222",
            },
        ]
        result = build_hierarchy_analyses(
            rows,
            [
                {
                    "table": "Dim",
                    "hierarchy": "Calendar",
                    "levels": "Year > Month",
                    "level_count": 2,
                }
            ],
            coverage_complete=True,
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].use_count, 4)
        self.assertEqual(result[0].status, STATUS_USED)

    def test_measure_rows_for_gui(self) -> None:
        result = self.analyse([measure_usage("Total")])
        rows = {row["name"]: row for row in measure_rows(result)}

        self.assertEqual(rows["Total"]["type"], "measure")
        self.assertEqual(rows["Total"]["size"], "-")
        self.assertIs(rows["Total"]["analysis"], self.by_name(result)["Total"])


class MetadataRowsTests(unittest.TestCase):
    def test_relationship_dependency_counts_ignore_column_rows(self) -> None:
        rows = [
            {
                "OBJECT_TYPE": "ACTIVE_RELATIONSHIP",
                "OBJECT": "AutoDetected_x",
                "REFERENCED_OBJECT_TYPE": "COLUMN",
                "REFERENCED_OBJECT": "Col",
            },
            {
                "OBJECT_TYPE": "MEASURE",
                "TABLE": "Sales",
                "OBJECT": "M1",
                "REFERENCED_OBJECT_TYPE": "RELATIONSHIP",
                "REFERENCED_OBJECT": "AutoDetected_x",
            },
            {
                "OBJECT_TYPE": "MEASURE",
                "TABLE": "Sales",
                "OBJECT": "M1",
                "REFERENCED_OBJECT_TYPE": "RELATIONSHIP",
                "REFERENCED_OBJECT": "AutoDetected_x",
            },
            {
                "OBJECT_TYPE": "MEASURE",
                "TABLE": "Sales",
                "OBJECT": "M2",
                "REFERENCED_OBJECT_TYPE": "ACTIVE_RELATIONSHIP",
                "REFERENCED_OBJECT": "AutoDetected_x",
            },
        ]

        self.assertEqual(relationship_dependency_counts(rows), {"AutoDetected_x": 2})

    def test_relationship_auto_detection(self) -> None:
        from core.model import relationship_is_auto

        self.assertTrue(relationship_is_auto("AutoDetected_526c6f8a"))
        self.assertFalse(relationship_is_auto("526c6f8a-bde4-49fa-b1c4-79db0a095bfd"))
        self.assertFalse(relationship_is_auto("Relasi Dealer"))

    def test_m_query_rows_keeps_partitions_and_parameters(self) -> None:
        rows = m_query_rows(
            [
                {
                    "table": "Sales",
                    "partition": "Sales",
                    "source": "let Source = ... in Source",
                    "mode": "Import",
                    "state": "ready",
                },
                {
                    "table": "Sales",
                    "partition": "Sales Policy",
                    "source": "",
                    "source_expression": "let Source = ... in Source",
                    "mode": "Import",
                    "state": "evaluationError",
                },
                {
                    "table": "Dates",
                    "partition": "Dates",
                    "source": "let Dates = ... in Dates",
                    "mode": "Import",
                    "state": "ready",
                },
                {
                    "table": "CalcTable",
                    "partition": "CalcTable",
                    "source": "SUMMARIZE ( Sales, Sales[Key] )",
                    "source_type": "calculated",
                    "mode": "Import",
                    "state": "ready",
                },
            ],
            [
                {
                    "name": "ServerURL",
                    "kind": "Parameter",
                    "is_required": True,
                    "query_group": "Param",
                    "expression": '"server"',
                    "data_type": "Text",
                },
                {
                    "name": "Helper",
                    "kind": "Expression",
                    "query_group": "",
                    "expression": "1",
                    "data_type": "",
                },
            ],
        )

        sales = [row for row in rows if row["name"] == "Sales"]
        self.assertEqual(len(sales), 2)
        self.assertEqual([row["detail"] for row in sales], ["Sales", "refresh policy"])
        self.assertEqual(sales[0]["entry_key"], "table:Sales:p:Sales")
        self.assertEqual(sales[1]["entry_key"], "table:Sales:z:policy")
        self.assertEqual(sales[0]["kind"], "Table")
        self.assertIn("let Source", sales[0]["expression"])
        self.assertEqual(sales[0]["warning"], "evaluationError")
        by_name = {row["name"]: row for row in rows}
        self.assertEqual(by_name["Dates"]["detail"], "Dates")
        self.assertEqual(
            by_name["ServerURL"]["kind"],
            "M Parameter",
        )
        self.assertEqual(
            by_name["ServerURL"]["expression"],
            '"server" meta [IsParameterQuery=true, Type="Text", '
            "IsParameterQueryRequired=true]",
        )
        self.assertEqual(by_name["ServerURL"]["source"], "Param")
        self.assertEqual(by_name["Helper"]["kind"], "M Query")
        self.assertNotIn("CalcTable", by_name)
        self.assertEqual(rows[0]["kind"], "Table")

    def test_m_query_rows_reads_incremental_source_expression(self) -> None:
        rows = m_query_rows(
            [
                {
                    "table": "OCRKK",
                    "source": "",
                    "source_expression": "let Source = Sql.Database(...) in Source",
                    "mode": "Import",
                    "state": "ready",
                }
            ],
            [],
        )

        self.assertEqual(len(rows), 1)
        self.assertIn("Sql.Database", rows[0]["expression"])

    def test_model_snapshot_keeps_table_mode_and_relationships(self) -> None:
        value = ModelStats(
            model_name="Model",
            compatibility_level=1600,
            last_update="2026-01-01",
            columns=[],
            tables=[
                TableStat(
                    "Sales", 2, 10, 3000, 0,
                    storage_mode="DirectQuery", measure_count=4, partition_count=3,
                    expression="GENERATESERIES(1, 3)",
                    lineage_tag="sales-lineage",
                )
            ],
            segment_bytes=3000,
            artifact_bytes=0,
        )

        payload = json.loads(
            model_snapshot(value, "Workspace", [{"name": "Rel", "is_active": True}])
        )

        self.assertEqual(payload["tables"][0]["storage_mode"], "DirectQuery")
        self.assertEqual(payload["tables"][0]["measure_count"], 4)
        self.assertEqual(payload["tables"][0]["partition_count"], 3)
        self.assertEqual(payload["tables"][0]["expression"], "GENERATESERIES(1, 3)")
        self.assertEqual(payload["tables"][0]["lineage_tag"], "sales-lineage")
        self.assertEqual(payload["relationships"][0]["name"], "Rel")

    def test_model_snapshot_keeps_functions(self) -> None:
        value = ModelStats(
            model_name="Model",
            compatibility_level=1600,
            last_update="2026-01-01",
            columns=[],
            tables=[],
            segment_bytes=0,
            artifact_bytes=0,
            functions=[
                FunctionStat(
                    name="PercentageGrowth",
                    function_id=56708,
                    expression="(x: SCALAR) => x",
                )
            ],
        )

        payload = json.loads(model_snapshot(value))

        self.assertEqual(payload["functions"][0]["name"], "PercentageGrowth")
        self.assertEqual(payload["functions"][0]["function_id"], 56708)

    def test_model_snapshot_keeps_table_dependencies_and_roles(self) -> None:
        value = ModelStats(
            model_name="Model",
            compatibility_level=1600,
            last_update="2026-01-01",
            columns=[],
            tables=[
                TableStat(
                    "Time Intelligence",
                    2,
                    1,
                    100,
                    0,
                    is_calculation_group=True,
                )
            ],
            segment_bytes=0,
            artifact_bytes=0,
        )

        payload = json.loads(
            model_snapshot(
                value,
                roles=[
                    {
                        "name": "Dealer",
                        "permissions": [
                            {"table": "Pages", "expression": "", "has_ols": True}
                        ],
                    }
                ],
                table_dependencies=[
                    {
                        "OBJECT_TYPE": "MEASURE",
                        "TABLE": "Sales",
                        "OBJECT": "Total",
                        "REFERENCED_OBJECT_TYPE": "TABLE",
                        "REFERENCED_TABLE": "Sales",
                        "REFERENCED_OBJECT": "Sales",
                        "EXPRESSION": "SUM(Sales[Amount])",
                    }
                ],
            )
        )

        self.assertTrue(payload["tables"][0]["is_calculation_group"])
        self.assertEqual(payload["roles"][0]["name"], "Dealer")
        self.assertEqual(len(payload["table_dependencies"]), 1)
        self.assertNotIn("EXPRESSION", payload["table_dependencies"][0])
        self.assertEqual(
            payload["table_dependencies"][0]["REFERENCED_TABLE"], "Sales"
        )


class WriteWorkbookTests(unittest.TestCase):
    def test_workbook_contains_expected_sheets(self) -> None:
        result = AnalysisResult(
            dataset_id="ds",
            dataset_name="Uji",
            workspace_id="ws",
            workspace_name="Contoh",
            analyzed_at="2026-01-01T00:00:00+00:00",
            stats=stats(),
            columns=[
                ColumnAnalysis(
                    column=column("Customer"),
                    status=STATUS_UNUSED,
                    reason="Tidak ada referensi",
                    report_records=[
                        {
                            "report_id": "r1",
                            "report_name": "Report A",
                            "report_workspace": "ws",
                            "page_name": "Overview",
                            "visual_title": "List",
                            "visual_type": "tableEx",
                            "usage_kind": "field",
                            "field_kind": "Column",
                            "detail": "Values",
                        }
                    ],
                    model_refs=[
                        ModelReference("measure", "'Sales'[Total]", "measure", blocking=False),
                        ModelReference(
                            "measure",
                            "'Sales'[Helper]",
                            "measure (depth 2)",
                            blocking=False,
                            depth=2,
                        ),
                    ],
                )
            ],
            reports=[
                {
                    "report_id": "r1",
                    "name": "Report A",
                    "status": "ok",
                    "is_active": 1,
                }
            ],
            report_total=1,
            report_scanned=1,
            report_skipped=0,
            report_failed=0,
            method="admin",
            coverage="1 report",
            coverage_complete=True,
            measures=[
                MeasureAnalysis(
                    measure=MeasureStat(
                        table="Sales",
                        measure="Total",
                        expression="SUM(Sales[Qty])",
                    ),
                    status=STATUS_USED,
                    reason="Used di 1 titik pada 1 report.",
                )
            ],
            functions=[
                FunctionAnalysis(
                    function=FunctionStat(
                        name="OrphanFunction",
                        function_id=99,
                        expression="(x: SCALAR) => x",
                    ),
                    status=STATUS_UNUSED,
                    reason="No references in the model.",
                )
            ],
        )
        target = Path(tempfile.mkdtemp()) / "hasil.xlsx"

        path = write_workbook(result, target)

        import pandas as pd

        book = pd.ExcelFile(path)
        self.addCleanup(book.close)
        self.assertEqual(
            book.sheet_names,
            [
                "01_Summary",
                "02_Columns",
                "03_Report_Usage",
                "04_Model_Usage",
                "05_Reports",
                "06_Tables",
                "07_Unresolved",
                "08_Measures",
                "09_Health",
                "10_BestPractice_Model",
                "11_BestPractice_Model_Rules",
                "12_Functions",
                    ],
        )
        columns = pd.read_excel(book, "02_Columns")
        self.assertEqual(columns.loc[0, "Column"], "Customer")
        self.assertEqual(columns.loc[0, "Status"], STATUS_UNUSED)
        self.assertEqual(int(columns.loc[0, "Uses"]), 2)
        self.assertEqual(int(columns.loc[0, "Direct references"]), 1)
        self.assertEqual(int(columns.loc[0, "Transitive references"]), 1)
        measures = pd.read_excel(book, "08_Measures")
        self.assertEqual(measures.loc[0, "Measure"], "Total")
        self.assertEqual(measures.loc[0, "Status"], STATUS_USED)
        for header in ("Uses", "Direct references", "Transitive references"):
            self.assertIn(header, list(measures.columns))
        model_usage = pd.read_excel(book, "04_Model_Usage")
        self.assertIn("Depth", list(model_usage.columns))
        functions = pd.read_excel(book, "12_Functions")
        self.assertEqual(functions.loc[0, "Name"], "OrphanFunction")
        self.assertEqual(functions.loc[0, "Status"], STATUS_UNUSED)
        self.assertEqual(int(functions.loc[0, "Uses"]), 0)
        self.assertEqual(
            sorted(int(value) for value in model_usage["Depth"]), [1, 2]
        )
        health = pd.read_excel(book, "09_Health", keep_default_na=False)
        self.assertEqual(list(health.columns)[:3], ["Severity", "Area", "Rule"])
        self.assertIn("isolated_table", list(health["Rule"]))
        bp_rules = pd.read_excel(
            book, "11_BestPractice_Model_Rules", keep_default_na=False
        )
        self.assertEqual(len(bp_rules), 71)
        self.assertIn("Rule ID", list(bp_rules.columns))
        self.assertIn("Status", list(bp_rules.columns))
        bp_model = pd.read_excel(
            book, "10_BestPractice_Model", keep_default_na=False
        )
        self.assertIn("Rule ID", list(bp_model.columns))


class ModelReferenceTests(unittest.TestCase):
    class FakeClient:
        endpoint = "powerbi://test"
        catalog = "Model"
        server_version = "17.0"
        catalog_info = {}

        def __init__(self, rows):
            self.rows = rows

        def query(self, dmv):
            return self.rows.get(dmv, [])

    def model(self) -> LiveModel:
        rows = {
            "TMSCHEMA_MODEL": [{"ID": 1, "Name": "Model", "CompatibilityLevel": 1600}],
            "TMSCHEMA_TABLES": [
                {"ID": 2, "Name": "Sales", "IsHidden": False},
                {"ID": 3, "Name": "Product", "IsHidden": False},
                {"ID": 4, "Name": "Parameter Posisi", "IsHidden": False},
                {"ID": 5, "Name": "Sales Copy", "IsHidden": False},
                {"ID": 6, "Name": "TestingMaster", "IsHidden": False},
                {"ID": 7, "Name": "CopyTable", "IsHidden": False},
            ],
            "TMSCHEMA_COLUMNS": [
                {"ID": 10, "TableID": 2, "ExplicitName": "Customer", "Type": 1, "ExplicitDataType": 2},
                {"ID": 11, "TableID": 2, "ExplicitName": "Qty", "Type": 1, "ExplicitDataType": 6},
                {"ID": 12, "TableID": 2, "ExplicitName": "Year", "Type": 1, "ExplicitDataType": 6},
                {"ID": 13, "TableID": 2, "ExplicitName": "Month", "Type": 1, "ExplicitDataType": 2, "SortByColumnID": 12},
                {
                    "ID": 14,
                    "TableID": 2,
                    "ExplicitName": "Customer Copy",
                    "Type": 2,
                    "ExplicitDataType": 2,
                    "Expression": "[Customer]",
                },
                {"ID": 20, "TableID": 3, "ExplicitName": "Name", "Type": 1, "ExplicitDataType": 2, "IsKey": True},
                {"ID": 21, "TableID": 4, "ExplicitName": "Parameter", "Type": 1, "ExplicitDataType": 2},
                {"ID": 30, "TableID": 6, "ExplicitName": "Name", "Type": 4, "ColumnOriginID": 20},
                {"ID": 31, "TableID": 7, "ExplicitName": "Name", "Type": 4, "ColumnOriginID": 20},
            ],
            "TMSCHEMA_MEASURES": [
                {
                    "ID": 30,
                    "TableID": 2,
                    "Name": "Total Sales",
                    "Expression": "SUM ( Sales[Qty] )",
                },
                {
                    "ID": 31,
                    "TableID": 2,
                    "Name": "Helper",
                    "Expression": "[Total Sales] * 2",
                },
                {
                    "ID": 32,
                    "TableID": 2,
                    "Name": "Max Pages",
                    "Expression": "MAX ( Sales[Qty] )",
                },
                {
                    "ID": 33,
                    "TableID": 2,
                    "Name": "Uses Max",
                    "Expression": "'Sales'[Max Pages] + 1",
                },
                {
                    "ID": 34,
                    "TableID": 2,
                    "Name": "Pct In",
                    "Expression": "1",
                },
                {
                    "ID": 35,
                    "TableID": 2,
                    "Name": "Pct Out",
                    "Expression": "1",
                },
                {
                    "ID": 36,
                    "TableID": 2,
                    "Name": "Testingw",
                    "Expression": "PercentageGrowth([Pct In], [Pct Out])",
                },
            ],
            "TMSCHEMA_PARTITIONS": [
                {
                    "ID": 40,
                    "TableID": 2,
                    "Name": "Sales",
                    "Mode": 0,
                    "QueryDefinition": (
                        'let Source = ... , Added = Table.AddColumn(Source, "Flag", '
                        "each [Qty] * 2 ) in Added"
                    ),
                },
                {
                    "ID": 41,
                    "TableID": 4,
                    "Name": "Parameter Posisi",
                    "Mode": 0,
                    "Type": 2,
                    "QueryDefinition": (
                        '{\n    ("Qty", NAMEOF(\'Sales\'[Qty]), 0),\n'
                        '    ("Tahun", NAMEOF(\'Sales\'[Year]), 1)\n}'
                    ),
                },
                {
                    "ID": 42,
                    "TableID": 5,
                    "Name": "Sales Copy",
                    "Mode": 0,
                    "QueryDefinition": 'let Source = #"Sales" in Source',
                },
                {
                    "ID": 43,
                    "TableID": 6,
                    "Name": "TestingMaster",
                    "Mode": 0,
                    "Type": 2,
                    "QueryDefinition": "DISTINCT ( Product[Name] )",
                },
                {
                    "ID": 44,
                    "TableID": 7,
                    "Name": "CopyTable",
                    "Mode": 0,
                    "Type": 2,
                    "QueryDefinition": 'ROW ( "Name", "x" )',
                },
            ],
            "TMSCHEMA_REFRESH_POLICIES": [
                {
                    "TableID": 2,
                    "PolicyType": 0,
                    "Mode": 0,
                    "SourceExpression": (
                        "let\n"
                        '    Source = Sql.Database("srv","db"),\n'
                        '    dbo_t = Source{[Schema="dbo",Item="t"]}[Data],\n'
                        "    Filtered = Table.SelectRows(dbo_t, each "
                        "[period] >= RangeStart and [period] < RangeEnd),\n"
                        '    Renamed = Table.RenameColumns(Filtered, {{"period", "Qty"}})\n'
                        "in\n"
                        "    Renamed"
                    ),
                }
            ],
            "TMSCHEMA_RELATIONSHIPS": [
                {"ID": 50, "FromColumnID": 10, "ToColumnID": 20}
            ],
            "TMSCHEMA_HIERARCHIES": [
                {"ID": 70, "TableID": 2, "Name": "Calendar", "IsHidden": False}
            ],
            "TMSCHEMA_LEVELS": [
                {"ID": 60, "HierarchyID": 70, "ColumnID": 12, "Name": "Year", "Ordinal": 0}
            ],
            "TMSCHEMA_ROLES": [{"ID": 90, "Name": "Region"}],
            "TMSCHEMA_TABLE_PERMISSIONS": [
                {
                    "ID": 80,
                    "RoleID": 90,
                    "TableID": 2,
                    "FilterExpression": 'Sales[Customer] = "A"',
                },
                {
                    "ID": 81,
                    "RoleID": 90,
                    "TableID": 3,
                    "FilterExpression": '[Name] = "A"',
                },
            ],
        }
        return LiveModel(self.FakeClient(rows))

    def test_references_cover_model_objects(self) -> None:
        refs = model_references(self.model())

        def kinds(name: str, table: str = "sales") -> set[str]:
            return {
                ref.kind for ref in refs.get((table, name.casefold()), [])
            }

        self.assertIn("measure", kinds("Qty"))
        self.assertIn("langkah M", kinds("Qty"))
        self.assertIn("relationship", kinds("Customer"))
        self.assertIn("RLS", kinds("Customer"))
        self.assertIn("hierarchy", kinds("Year"))
        self.assertIn("sort by", kinds("Year"))
        self.assertIn("relationship", kinds("Name", table="product"))

    def test_calculated_table_column_is_not_counted_twice(self) -> None:
        refs = model_references(self.model())
        items = refs[("product", "name")]
        column_owners = {
            ref.object for ref in items if ref.kind == "calculated table column"
        }
        self.assertIn("'CopyTable'[Name]", column_owners)
        self.assertNotIn("'TestingMaster'[Name]", column_owners)
        tables = {
            ref.object for ref in items if ref.kind == "calculated table"
        }
        self.assertIn("calculated table 'TestingMaster'", tables)

    def test_calculated_column_resolves_unqualified_column(self) -> None:
        refs = model_references(self.model())
        calculated = [
            ref
            for ref in refs[("sales", "customer")]
            if ref.kind == "calculated column"
        ]

        self.assertEqual(
            [ref.object for ref in calculated], ["'Sales'[Customer Copy]"]
        )

    def test_passthrough_query_marks_source_columns(self) -> None:
        refs = model_references(self.model())
        passthrough = [
            ref
            for ref in refs[("sales", "qty")]
            if ref.kind == "Power Query" and ref.object.startswith("query ")
        ]

        self.assertEqual(
            [ref.object for ref in passthrough], ["query 'Sales Copy'"]
        )

    def test_incremental_refresh_marks_date_column(self) -> None:
        refs = model_references(self.model())
        refresh = [
            ref
            for ref in refs[("sales", "qty")]
            if ref.kind == "Power Query" and "incremental" in ref.object
        ]

        self.assertEqual(len(refresh), 1)
        self.assertEqual(refresh[0].detail, "incremental refresh column 'Qty'")

    def test_field_parameter_is_detected_once(self) -> None:
        refs = model_references(self.model())
        qty = [ref for ref in refs[("sales", "qty")] if ref.kind == "field parameter"]

        self.assertEqual(len(qty), 1)
        self.assertEqual(qty[0].object, "'Parameter Posisi'")
        self.assertEqual(qty[0].detail, "field parameter 'Parameter Posisi'")
        self.assertNotIn(
            "calculated table",
            {ref.kind for ref in refs[("sales", "qty")]},
        )
        self.assertIn("field parameter", {ref.kind for ref in refs[("sales", "year")]})

    def test_measure_to_measure_reference(self) -> None:
        refs = measure_references(self.model())
        referenced = refs.get(("sales", "total sales"), [])

        self.assertTrue(referenced)
        self.assertEqual(referenced[0].kind, "measure")
        self.assertEqual(referenced[0].source_measure, "Helper")
        self.assertEqual(referenced[0].object, "'Sales'[Helper]")
        self.assertFalse(referenced[0].blocking)

    def test_udf_arguments_are_measure_references(self) -> None:
        refs = measure_references(self.model())
        for name in ("pct in", "pct out"):
            pairs = {
                (ref.kind, ref.object)
                for ref in refs.get(("sales", name), [])
            }
            self.assertIn(("measure", "'Sales'[Testingw]"), pairs)

    def test_measure_reference_is_not_blocking(self) -> None:
        refs = model_references(self.model())
        measure_refs = [
            ref for ref in refs[("sales", "qty")] if ref.kind == "measure"
        ]

        self.assertTrue(measure_refs)
        self.assertFalse(measure_refs[0].blocking)

    def test_reference_depth_separates_direct_and_indirect(self) -> None:
        refs = model_references(self.model())
        qty_refs = [
            ref for ref in refs[("sales", "qty")] if ref.kind == "measure"
        ]
        by_object = {ref.object: ref for ref in qty_refs}

        self.assertEqual(by_object["'Sales'[Total Sales]"].depth, 1)
        self.assertEqual(by_object["'Sales'[Helper]"].depth, 2)

        measure_refs = measure_references(self.model())
        total_refs = measure_refs[("sales", "total sales")]
        self.assertEqual(total_refs[0].depth, 1)

    def test_unqualified_rls_filter_uses_permission_table(self) -> None:
        refs = model_references(self.model())
        kinds = {ref.kind for ref in refs[("product", "name")]}
        self.assertIn("RLS", kinds)

    def test_key_column_reference_is_detected(self) -> None:
        refs = model_references(self.model())
        kinds = {ref.kind for ref in refs[("product", "name")]}
        self.assertIn("key column", kinds)

    def test_table_qualified_measure_reference_is_resolved(self) -> None:
        refs = measure_references(self.model())
        max_pages = refs[("sales", "max pages")]

        self.assertTrue(max_pages)
        self.assertEqual(max_pages[0].kind, "measure")
        self.assertEqual(max_pages[0].source_measure, "Uses Max")

    def test_use_count_skips_m_step_and_visual_sort(self) -> None:
        analysis = ColumnAnalysis(
            column=column("Qty"),
            status=STATUS_USED,
            reason="",
            model_refs=[
                ModelReference("measure", "'Sales'[Total Sales]", "", blocking=False),
                ModelReference("langkah M", "query 'Sales'", ""),
            ],
            report_records=[
                {"usage_kind": "field", "report_id": "r1"},
                {"usage_kind": "sort", "report_id": "r1"},
            ],
        )

        self.assertEqual(len(analysis.direct_refs), 2)
        self.assertEqual(len(analysis.counted_refs), 1)
        self.assertEqual(analysis.use_count, 2)


class FunctionAnalysisTests(unittest.TestCase):
    def stats(
        self,
        *,
        measure_expression: str = "",
        column_expression: str = "",
        function_expression: str = "",
    ) -> SimpleNamespace:
        return SimpleNamespace(
            functions=[
                FunctionStat(
                    name="PercentageGrowth",
                    function_id=56708,
                    expression=function_expression,
                )
            ],
            measures=[
                SimpleNamespace(
                    table="Sales",
                    measure="Growth",
                    expression=measure_expression,
                )
            ],
            columns=[
                SimpleNamespace(
                    table="Sales",
                    column="Growth Calc",
                    is_calculated=True,
                    expression=column_expression,
                )
            ],
        )

    def test_unused_function(self) -> None:
        analysis = build_function_analyses(self.stats())
        self.assertEqual(len(analysis), 1)
        self.assertEqual(analysis[0].status, STATUS_UNUSED)
        self.assertEqual(analysis[0].use_count, 0)

    def test_measure_caller_is_detected(self) -> None:
        analysis = build_function_analyses(
            self.stats(measure_expression="PercentageGrowth([A], [B])")
        )
        self.assertEqual(analysis[0].status, STATUS_USED)
        self.assertEqual(analysis[0].model_refs[0].kind, "measure")
        self.assertEqual(analysis[0].model_refs[0].object, "'Sales'[Growth]")

    def test_calculated_column_caller_is_detected(self) -> None:
        analysis = build_function_analyses(
            self.stats(column_expression="PercentageGrowth([A], [B])")
        )
        self.assertEqual(analysis[0].model_refs[0].kind, "calculated column")

    def test_function_caller_is_detected(self) -> None:
        value = self.stats()
        value.functions.append(
            FunctionStat(
                name="Helper",
                function_id=56709,
                expression="PercentageGrowth([A], [B])",
            )
        )
        analysis = build_function_analyses(value)
        growth = next(
            item
            for item in analysis
            if item.function.name == "PercentageGrowth"
        )
        self.assertEqual(growth.model_refs[0].kind, "user-defined function")
        self.assertEqual(growth.model_refs[0].object, "function 'Helper'")

    def test_string_literal_is_not_a_call(self) -> None:
        analysis = build_function_analyses(
            self.stats(measure_expression='"PercentageGrowth("')
        )
        self.assertEqual(analysis[0].status, STATUS_UNUSED)


class AnalyzeDatasetSessionTests(unittest.TestCase):
    """Analisa web memakai sesi in-memory dan tidak menulis database."""

    def test_model_only_session_skips_reports_and_disk(self) -> None:
        column = ColumnStat(
            table="Dim",
            column="Name",
            column_id=1,
            column_type="Data",
            data_type="Text",
            format_string="",
            display_folder="",
            is_hidden=False,
            is_calculated=False,
            sort_by_column="",
            expression="",
            size_data_bytes=100,
            size_hierarchy_bytes=50,
            rows=10,
            size_dictionary_bytes=25,
        )
        table = TableStat(
            table="Dim",
            column_count=1,
            rows=10,
            size_data_bytes=100,
            size_hierarchy_bytes=50,
            size_dictionary_bytes=25,
        )
        model_stats = ModelStats(
            model_name="Model Uji",
            compatibility_level=1600,
            last_update="2026-11-19T00:00:00",
            columns=[column],
            tables=[table],
            segment_bytes=0,
            artifact_bytes=0,
        )

        class Client:
            def query(self, _name: str) -> list[dict]:
                return []

            def close(self) -> None:
                pass

        session = sqlite3.connect(":memory:")
        session.row_factory = sqlite3.Row
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / "katalog.db"
            with patch("core.usage_service.open_client", return_value=Client()), patch(
                "core.usage_service.LiveModel", return_value=object()
            ), patch(
                "core.usage_service.read_model_stats", return_value=model_stats
            ), patch(
                "core.usage_service.read_model_metadata", return_value={}
            ), patch(
                "core.usage_service.model_references", return_value={}
            ), patch(
                "core.usage_service.measure_references", return_value={}
            ):
                result = analyze_dataset(
                    workspace_id="11111111-2222-3333-4444-555555555555",
                    workspace_name="Workspace Uji",
                    dataset_id="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                    dataset_name="Model Uji",
                    principal=ServicePrincipal("t", "c", "s"),
                    include_reports=False,
                    session=session,
                )

            self.assertFalse(database.exists())
            self.assertFalse(result.reports_included)
            self.assertFalse(result.coverage_complete)
            self.assertEqual(result.reports, [])
            self.assertEqual(result.method, "model")
            self.assertEqual(field_usage(session, result.dataset_id), [])
            self.assertEqual(result.columns[0].status, STATUS_UNKNOWN)
            # Baris report dari run lama tidak boleh bocor ke snapshot model-only.
            save_report(
                session,
                report_id="r-lama",
                workspace_id="11111111-2222-3333-4444-555555555555",
                dataset_id=result.dataset_id,
                name="Report Lama",
                report_format="PBIR",
                modified_at="2026-11-18T00:00:00",
                status="ok",
                usage=ReportUsage(
                    report_format="PBIR",
                    pages=1,
                    visuals=1,
                    records=[
                        UsageRecord(
                            usage_kind="field",
                            field_kind="Column",
                            table="Dim",
                            field="Name",
                            page_id="p1",
                            page_name="Halaman 1",
                            visual_id="v1",
                            visual_title="Tabel",
                        )
                    ],
                ),
            )
            restored = snapshot_from_connection(session, result.dataset_id)
            self.assertIsNotNone(restored)
            self.assertFalse(restored.reports_included)
            self.assertFalse(restored.coverage_complete)
            self.assertEqual(restored.reports, [])
            self.assertEqual(restored.report_pages, {})
            self.assertEqual(restored.columns[0].report_records, [])
            self.assertEqual(restored.columns[0].status, STATUS_UNKNOWN)
        session.close()


    def test_report_discovery_failure_keeps_analysis_but_marks_coverage_incomplete(self) -> None:
        column = ColumnStat(
            table="Dim",
            column="Name",
            column_id=1,
            column_type="Data",
            data_type="Text",
            format_string="",
            display_folder="",
            is_hidden=False,
            is_calculated=False,
            sort_by_column="",
            expression="",
            size_data_bytes=100,
            size_hierarchy_bytes=50,
            rows=10,
            size_dictionary_bytes=25,
        )
        table = TableStat(
            table="Dim",
            column_count=1,
            rows=10,
            size_data_bytes=100,
            size_hierarchy_bytes=50,
            size_dictionary_bytes=25,
        )
        model_stats = ModelStats(
            model_name="Model Uji",
            compatibility_level=1600,
            last_update="",
            columns=[column],
            tables=[table],
            segment_bytes=0,
            artifact_bytes=0,
        )

        class Client:
            def query(self, _name: str) -> list[dict]:
                return []

            def close(self) -> None:
                pass

        session = connect_memory()
        self.addCleanup(lambda: close_quietly(session))
        with patch("core.usage_service.open_client", return_value=Client()), patch(
            "core.usage_service.LiveModel", return_value=object()
        ), patch(
            "core.usage_service.read_model_stats", return_value=model_stats
        ), patch(
            "core.usage_service.read_model_metadata", return_value={}
        ), patch(
            "core.usage_service.model_references", return_value={}
        ), patch(
            "core.usage_service.measure_references", return_value={}
        ):
            result = analyze_dataset(
                workspace_id="11111111-2222-3333-4444-555555555555",
                workspace_name="Workspace Uji",
                dataset_id="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                dataset_name="Model Uji",
                principal=ServicePrincipal("t", "c", "s"),
                include_reports=True,
                reports_provider=lambda: ReportDiscovery(
                    [], "fabric-downstream", ["Fabric downstream failed"], complete=False
                ),
                session=session,
            )

        self.assertTrue(result.reports_included)
        self.assertFalse(result.coverage_complete)
        self.assertEqual(result.method, "fabric-downstream")
        self.assertEqual(result.columns[0].status, STATUS_UNKNOWN)
        self.assertEqual(result.reports, [])


class AnalyzeDesktopTests(unittest.TestCase):
    class Client:
        def query(self, _name: str) -> list[dict]:
            return []

        def close(self) -> None:
            pass

    def _write_pbix(self, folder: Path, *, prop: str = "Customer") -> Path:
        path = folder / "Sales.pbix"
        report = definition(prop=prop)
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("DataModel", b"stub")
            archive.writestr("Report/definition/report.json", "{}")
            for part in report.parts:
                archive.writestr("Report/" + part.path, part.payload)
        return path

    def _run(
        self,
        path: Path | None,
        *,
        include_reports: bool = True,
        model_stats: ModelStats | None = None,
        expected_name: str = "Sales",
    ) -> tuple[AnalysisResult, sqlite3.Connection]:
        session = connect_memory()
        self.addCleanup(lambda: close_quietly(session))
        with patch("core.usage_service.open_client", return_value=self.Client()) as opened, patch(
            "core.usage_service.LiveModel", return_value=object()
        ), patch(
            "core.usage_service.read_model_stats", return_value=model_stats or stats()
        ), patch("core.usage_service.read_model_metadata", return_value={}), patch(
            "core.usage_service.model_references", return_value={}
        ), patch("core.usage_service.measure_references", return_value={}):
            result = analyze_desktop(
                port=51234,
                catalog="catalog-guid",
                dataset_id="local-test",
                dataset_name="Sales",
                report_path=path,
                include_reports=include_reports,
                expected_file_name=expected_name,
                session=session,
            )
        opened.assert_called_once()
        kwargs = opened.call_args.kwargs
        self.assertEqual(kwargs["port"], 51234)
        self.assertEqual(kwargs["catalog"], "catalog-guid")
        self.assertNotIn("tokens", kwargs)
        return result, session

    def test_local_report_analysis_and_snapshot_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write_pbix(Path(tmp))
            result, session = self._run(path)
            restored = snapshot_from_connection(session, "local-test")

        self.assertEqual(result.method, "local")
        self.assertTrue(result.reports_included)
        self.assertEqual(result.report_scanned, 1)
        self.assertEqual(result.workspace_name, "Power BI Desktop")
        self.assertEqual(result.source_file, f"File: {path.resolve()}")
        self.assertEqual(result.local_port, 51234)
        self.assertEqual(result.local_catalog, "catalog-guid")
        self.assertEqual(result.reports[0]["report_id"], "local")
        self.assertEqual(result.reports[0]["status"], "ok")
        customer = next(
            item for item in result.columns if item.column.column == "Customer"
        )
        self.assertEqual(customer.status, STATUS_USED)
        self.assertIsNotNone(restored)
        self.assertEqual(restored.method, "local")
        self.assertEqual(restored.source_file, f"File: {path.resolve()}")
        self.assertEqual(restored.local_port, 51234)
        self.assertEqual(restored.local_catalog, "catalog-guid")
        self.assertTrue(restored.reports_included)
        self.assertEqual(restored.reports[0]["report_id"], "local")

    def test_local_legacy_pbix_report_is_scanned(self) -> None:
        from tests.test_legacy_report import legacy_report

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Sales.pbix"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("DataModel", b"stub")
                archive.writestr(
                    "Report/Layout",
                    json.dumps(legacy_report()).encode("utf-16-le"),
                )
            result, _session = self._run(path)
        self.assertEqual(result.method, "local")
        self.assertEqual(result.reports[0]["status"], "ok")
        self.assertEqual(result.reports[0]["report_format"], "PBIR-Legacy")
        customer = next(
            item for item in result.columns if item.column.column == "Customer"
        )
        self.assertEqual(customer.status, STATUS_USED)

    def test_local_model_only_keeps_partial_coverage(self) -> None:
        result, session = self._run(None, include_reports=False)
        restored = snapshot_from_connection(session, "local-test")
        self.assertEqual(result.method, "local")
        self.assertFalse(result.reports_included)
        self.assertFalse(result.coverage_complete)
        self.assertEqual(result.columns[0].status, STATUS_UNKNOWN)
        self.assertEqual(result.reports, [])
        self.assertEqual(restored.local_port, 51234)
        self.assertFalse(restored.reports_included)

    def test_local_report_mismatch_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write_pbix(Path(tmp))
            other = ModelStats(
                model_name="Other",
                compatibility_level=1600,
                last_update="",
                columns=[
                    ColumnStat(
                        table="Other",
                        column="Other Column",
                        column_id=1,
                        column_type="Data",
                        data_type="Text",
                        format_string="",
                        display_folder="",
                        is_hidden=False,
                        is_calculated=False,
                        sort_by_column="",
                        expression="",
                        size_data_bytes=100,
                        size_hierarchy_bytes=0,
                        rows=10,
                    )
                ],
                tables=[TableStat("Other", 1, 10, 100, 0)],
                segment_bytes=100,
                artifact_bytes=0,
                measures=[],
            )
            with self.assertRaises(ExtractionError) as ctx:
                self._run(path, model_stats=other)
        self.assertIn("does not match", str(ctx.exception))
        self.assertIn("Include report usage", str(ctx.exception))

    def test_local_report_filename_mismatch_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write_pbix(Path(tmp))
            with self.assertRaises(ExtractionError) as ctx:
                self._run(path, expected_name="Different")
        self.assertIn("does not match", str(ctx.exception))


class SnapshotTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = connect_memory()
        self.addCleanup(lambda: close_quietly(self.conn))
        conn = self.conn
        if True:
            initialize(conn)
            stats_value = stats()
            save_columns(conn, "ds", stats_value.columns)
            save_measures(
                conn,
                "ds",
                stats_value.measures,
                {
                    ("sales", "helper"): [
                        {
                            "kind": "measure",
                            "object": "'Sales'[Total]",
                            "detail": "used by measure",
                            "blocking": False,
                            "source_table": "Sales",
                            "source_measure": "Total",
                        }
                    ]
                },
            )
            save_model_refs(
                conn,
                "ds",
                [
                    {
                        "table": "sales",
                        "column": "customer",
                        "kind": "relationship",
                        "object": "'product'[name]",
                        "detail": "relasi",
                        "blocking": True,
                    }
                ],
            )
            save_m_queries(
                conn,
                "ds",
                [
                    {
                        "name": "Sales",
                        "kind": "Table",
                        "source": "Import",
                        "expression": "let Source = ... in Source",
                        "warning": "",
                        "detail": "Sales",
                        "entry_key": "table:Sales:p:Sales",
                    },
                    {
                        "name": "Sales",
                        "kind": "Table",
                        "source": "Import",
                        "expression": "let Source = ... in Source",
                        "warning": "",
                        "detail": "refresh policy",
                        "entry_key": "table:Sales:z:policy",
                    },
                ],
            )
            save_report(
                conn,
                report_id="r1",
                workspace_id="ws",
                dataset_id="ds",
                name="Report A",
                report_format="PBIR",
                modified_at="2026-01-01T00:00:00Z",
                status="ok",
                usage=ReportUsage(
                    report_format="PBIR",
                    records=[
                        UsageRecord(
                            "field", "Column", "Sales", "Customer",
                            page_id="p1", page_name="Overview",
                        )
                    ],
                ),
            )
            save_run(
                conn,
                {
                    "scan_id": "s1",
                    "dataset_id": "ds",
                    "workspace_id": "ws",
                    "dataset_name": "Uji",
                    "started_at": "2026-01-01T09:59:00+00:00",
                    "finished_at": "2026-01-01T10:00:00+00:00",
                    "status": "Succeeded",
                    "report_total": 1,
                    "report_scanned": 1,
                    "report_skipped": 0,
                    "report_failed": 0,
                    "report_unsupported": 0,
                    "coverage_complete": 1,
                    "model_json": model_snapshot(
                        stats_value,
                        "Workspace",
                        [{"name": "Rel", "is_active": True}],
                    ),
                    "column_count": 2,
                    "unused_count": 1,
                    "unused_bytes": 2000,
                    "dataset_bytes": 3000,
                    "coverage": "1 report · 1 dipindai",
                },
            )

    def test_snapshot_restores_sizes_usage_and_verdicts(self) -> None:
        result = snapshot_from_connection(self.conn, "ds")

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.dataset_name, "Uji")
        self.assertEqual(result.stats.dataset_bytes, 3000)
        self.assertEqual(len(result.columns), 2)
        by_name = {column.column.column: column for column in result.columns}
        self.assertEqual(by_name["Customer"].status, STATUS_BLOCKER)
        self.assertEqual(by_name["Qty"].status, STATUS_UNUSED)
        self.assertEqual(result.report_total, 1)
        self.assertEqual(result.analyzed_at, "2026-01-01T10:00:00+00:00")
        self.assertTrue(result.coverage_complete)
        self.assertEqual(result.method, "cache")
        self.assertEqual(result.relationships[0]["name"], "Rel")
        self.assertEqual(result.report_pages["r1"][0]["page_name"], "Overview")
        self.assertEqual(result.report_pages["r1"][0]["field_count"], 1)
        self.assertEqual(result.m_queries[0]["name"], "Sales")
        self.assertEqual(
            [row["detail"] for row in result.m_queries if row["name"] == "Sales"],
            ["Sales", "refresh policy"],
        )
        self.assertEqual(len(result.functions), 1)
        self.assertEqual(result.functions[0].function.name, "OrphanFunction")
        self.assertEqual(result.functions[0].status, STATUS_UNUSED)

    def test_snapshot_restores_measures(self) -> None:
        result = snapshot_from_connection(self.conn, "ds")

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(len(result.measures), 3)
        helper = next(
            item for item in result.measures if item.measure.measure == "Helper"
        )
        self.assertEqual(len(helper.model_refs), 1)
        self.assertFalse(helper.model_refs[0].blocking)
        self.assertEqual(helper.model_refs[0].source_measure, "Total")

    def test_missing_snapshot_returns_none(self) -> None:
        self.assertIsNone(snapshot_from_connection(self.conn, "lain"))


class AnalysisHelperTests(unittest.TestCase):
    def test_save_report_helper_is_reusable(self) -> None:
        conn = connect_memory()
        self.addCleanup(lambda: close_quietly(conn))
        save_report(
            conn,
            report_id="r1",
            workspace_id="ws",
            dataset_id="ds",
            name="Report",
            report_format="PBIR",
            modified_at="",
            status="ok",
            usage=ReportUsage(
                report_format="PBIR",
                records=[UsageRecord("field", "Column", "Sales", "Qty")],
            ),
        )

        from core.usage_store import field_usage

        self.assertEqual(len(field_usage(conn, "ds")), 1)


if __name__ == "__main__":
    unittest.main()
