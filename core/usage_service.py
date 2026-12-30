"""Orkestrasi analisa semantic model: ukuran kolom + pemakaian di report.

Alur satu kali analisa:

1. buka XMLA workspace (read-only) lalu baca TMSCHEMA + DMV storage
   (:mod:`core.column_stats`) untuk ukuran per kolom,
2. susun referensi kolom dari objek model (measure, relasi, hierarchy, sort by,
   RLS, calculation item, KPI, langkah M) tanpa koneksi tambahan,
3. daftar report pemakai dataset lewat Fabric REST beta downstream relations
   (langsung, tanpa Admin API),
4. unduh ``getDefinition`` hanya untuk report baru/berubah lalu scan
   (:mod:`core.report_usage`) dan simpan hasilnya di SQLite ``:memory:``
   (:mod:`core.usage_store`),
5. agregasi per kolom, verdict, dan ekspor XLSX.

Semua I/O jaringan lewat modul yang sudah ada (``core.open_client``,
``core.FabricReportClient``, ``core.powerbi_rest``). Fungsi inti bisa
diuji tanpa jaringan dengan menyuntikkan ``stats``, ``reports``, dan
``definition_loader``.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping
from uuid import uuid4

from .auth import EntraTokens, ServicePrincipal, UserSession
from .column_stats import ModelStats, read_model_stats
from .errors import ExtractionError
from .fabric_api import (
    ReportDefinition,
)
from .model import (
    LiveModel,
    read_model_metadata,
)
from .pbix import validate_desktop_report
from .report_usage import scan_definition
from .usage_store import (
    close_quietly,
    connect_memory,
    field_usage,
    initialize,
    report_measures,
    report_pages as stored_report_pages,
    reports as stored_reports,
    save_columns,
    save_hierarchies,
    save_m_queries,
    save_measures,
    save_model_refs,
    save_run,
    unresolved as stored_unresolved,
    utc_now,
)
from .xmla_client import XmlaError, open_client, workspace_endpoint


from .analysis_scan import (  # noqa: F401 - re-export pemakai lama
    DEFINITION_POLL_WAIT,
    FORMAT_RDL,
    INACCESSIBLE_RETRY_HOURS,
    INACCESSIBLE_STATUSES,
    APP_REPORT_PREFIX,
    APP_ZERO_WIDTH,
    PERSONAL_WORKSPACE_TYPES,
    SUPPORTED_FORMATS,
    ReportEntry,
    ReportDiscovery,
    ScanCounters,
    discover_reports,
    load_local_pbix_definition,
    normalize_report_format,
    scan_reports,
    DefinitionLoader,
    _silent,
)
from .analysis_deps import (  # noqa: F401 - re-export pemakai lama
    ERROR_PARTITION_STATES,
    NAMEOF_CALL,
    TABLE_DEPENDENCY_FIELDS,
    build_analysis,
    build_function_analyses,
    build_hierarchy_analyses,
    find_field_parameter_refs,
    m_query_rows,
    measure_edges,
    measure_references,
    measure_verdict,
    model_references,
    relationship_dependency_counts,
    trim_table_dependencies,
    verdict,
)
from .analysis_model import (  # noqa: F401 - re-export pemakai lama
    AnalysisResult,
    ColumnAnalysis,
    FunctionAnalysis,
    HierarchyAnalysis,
    MeasureAnalysis,
    ModelReference,
    ReportMeasureAnalysis,
)
from .analysis_common import (  # noqa: F401 - re-export pemakai lama
    DATA_TYPE_DISPLAY,
    STATUS_BLOCKER,
    STATUS_UNKNOWN,
    STATUS_UNUSED,
    Log,
    Progress,
    STATUS_USED,
    UNCOUNTED_REF_KINDS,
    UNCOUNTED_USAGE_KINDS,
    analysis_use_count,
    display_data_type,
    format_bytes,
    is_counted_record,
    is_counted_reference,
    report_url,
)


COVERAGE_MODEL_ONLY = "reports not included · model metadata only"

BLOCKING_KINDS = {
    "relationship",
    "sort by",
    "hierarchy",
    "RLS",
    "column permission",
    "calculation item",
    "KPI",
    "calculated column",
    "calculated table",
    "calculated table column",
    "langkah M",
}
REPORT_USAGE_COLUMNS = [
    "Table", "Column", "Report", "Report ID", "Workspace", "Page",
    "Visual", "Visual type", "Usage", "Field kind", "Aggregation",
    "Detail", "Visual hidden",
]
MODEL_USAGE_COLUMNS = [
    "Table", "Column", "Kind", "Object", "Detail", "Depth", "Blocking",
]
REPORT_COLUMNS = [
    "Report", "Report ID", "Workspace ID", "Format", "Modified at",
    "Scanned at", "Status", "Pages", "Visuals", "Fields", "Unresolved",
    "Message", "Active",
]
UNRESOLVED_COLUMNS = [
    "Report", "Page", "Visual", "Query Ref", "Reason",
]
MEASURE_COLUMNS = [
    "Table", "Source", "Measure", "Data type", "Status", "Uses", "Reports",
    "Direct references", "Transitive references",
    "Format string", "Hidden", "Display folder", "Expression", "Note",
]
HEALTH_COLUMNS = [
    "Severity", "Area", "Rule", "Object", "Table", "Column", "Measure",
    "Report", "Page", "Visual", "Size", "Detail", "Metrics",
]
BEST_PRACTICE_COLUMNS = [
    "Rule ID", "Rule", "Category", "Severity", "Object", "Table", "Name",
    "Kind", "Detail", "Size", "Rule score",
]
BEST_PRACTICE_RULE_COLUMNS = [
    "Rule ID", "Rule", "Category", "Severity", "Status", "Findings",
    "Score", "Reason",
]






# ---------------------------------------------------------------------------
# Daftar report
# ---------------------------------------------------------------------------








# ---------------------------------------------------------------------------
# Referensi kolom dari objek model
# ---------------------------------------------------------------------------
















# ---------------------------------------------------------------------------
# Analisa
# ---------------------------------------------------------------------------






























# ---------------------------------------------------------------------------
# Scan report (cache + simpan)
# ---------------------------------------------------------------------------










# ---------------------------------------------------------------------------
# Entry point jaringan
# ---------------------------------------------------------------------------
def analyze_dataset(
    *,
    workspace_id: str,
    workspace_name: str,
    dataset_id: str,
    dataset_name: str,
    principal: ServicePrincipal,
    include_other_workspaces: bool = True,
    include_reports: bool = True,
    refresh: bool = False,
    max_reports: int | None = None,
    scan_workers: int = 1,
    session: Any = None,
    log: Log = _silent,
    progress: Progress | None = None,
    should_stop: Callable[[], bool] | None = None,
    client_factory: Callable[[], Any] | None = None,
    reports_provider: Callable[..., Any] | None = None,
    definition_loader: Callable[[ReportEntry], ReportDefinition] | None = None,
) -> AnalysisResult:
    """Analisa satu semantic model (Service) tanpa mengubah model.

    ``session`` adalah koneksi SQLite in-memory milik pemanggil (web). Bila
    tidak diberikan, fungsi membuat koneksi ``:memory:`` sementara dan
    menutupnya setelah selesai; tidak ada file ``.db`` yang ditulis.
    ``include_reports=False`` melewati daftar + unduhan definisi report; verdict
    yang tidak punya referensi model menjadi ``Needs review`` karena cakupan
    report memang tidak lengkap.
    """
    principal.validate()

    tokens = EntraTokens(principal)
    interactive = isinstance(principal, UserSession)
    started_at = utc_now()
    endpoint = workspace_endpoint(principal.tenant_id or "myorg", workspace_name)
    log(f"Workspace: {workspace_name}")
    log(f"Semantic model: {dataset_name}")
    log(
        f"Auth: {type(principal).__name__}; "
        f"interactive_xmla={interactive}"
    )
    log("XMLA: connecting to the semantic model.")

    if client_factory is not None:
        client = client_factory()
    else:
        try:
            if interactive:
                from .xmla_worker_client import get_worker_client

                client = get_worker_client(endpoint, dataset_name, log=log)
            else:
                client = open_client(
                    endpoint=endpoint,
                    catalog=dataset_name,
                    tokens=tokens,
                    interactive=False,
                )
        except XmlaError as exc:
            hint = (
                "The Microsoft 365 account needs workspace access and XMLA Read."
                if getattr(principal, "is_user", False)
                else "the service principal needs workspace access."
            )
            raise ExtractionError(
                f"Cannot connect to the XMLA workspace '{workspace_name}': {exc}\n"
                "The dataset must be in a Premium/PPU/Fabric capacity with "
                "XMLA Read, and " + hint
            ) from exc
    dependencies: list[dict[str, Any]] = []
    try:
        model = LiveModel(client)
        stats = read_model_stats(client, model=model, log=log)
        metadata = read_model_metadata(model)
        try:
            dependencies = client.query("DISCOVER_CALC_DEPENDENCY")
        except XmlaError as exc:
            log(f"Dependency DMV is not available: {exc}")
    finally:
        client.close()

    if not stats.columns:
        raise ExtractionError(
            f"Semantic model '{dataset_name}' returned no columns. "
            "Check the catalog and make sure the service principal has XMLA Read access; "
            "the previous snapshot was not modified."
        )

    log(
        f"XMLA: model metadata loaded ({len(stats.columns)} columns, "
        f"{len(stats.measures)} measures)."
    )
    references = model_references(model)
    measure_refs = measure_references(model)
    log(
        f"Model columns: {len(stats.columns)}; measures: {len(stats.measures)}; "
        f"model references: "
        f"{sum(len(items) for items in references.values())} + "
        f"{sum(len(items) for items in measure_refs.values())} measure."
    )
    relationships = list(metadata.get("relationships") or [])
    dependency_counts = relationship_dependency_counts(dependencies)
    for relationship in relationships:
        name = str(relationship.get("name") or "")
        relationship["dependent_count"] = dependency_counts.get(name, 0)
    m_rows = m_query_rows(
        metadata.get("partitions") or [], metadata.get("expressions") or []
    )
    log(
        f"Model relationships: {len(relationships)}; relationship dependencies: "
        f"{sum(dependency_counts.values())}; M queries/parameters: {len(m_rows)}."
    )

    discovery_complete = True
    if include_reports:
        provider = reports_provider or discover_reports
        if provider is discover_reports:
            discovery = provider(
                principal,
                dataset_id=dataset_id,
                workspace_id=workspace_id,
                include_other_workspaces=include_other_workspaces,
                log=log,
            )
        else:
            discovery = provider()
        if isinstance(discovery, ReportDiscovery):
            entries = list(discovery.entries)
            method = discovery.method
            notes = list(discovery.notes)
            discovery_complete = bool(discovery.complete)
        else:
            # Kompatibilitas provider lama: (entries, method, notes).
            entries, method, notes = discovery
            entries = list(entries)
            notes = list(notes)
    else:
        entries = []
        method = "model"
        notes = [
            "Reports are not included: the analysis uses only model metadata, "
            "so columns/measures without model references are 'Needs review'."
        ]
        discovery_complete = False
        log(notes[0])

    conn = session if session is not None else connect_memory()
    owns_connection = session is None
    try:
        initialize(conn)
        save_columns(conn, dataset_id, stats.columns)
        save_measures(
            conn,
            dataset_id,
            stats.measures,
            {
                key: [
                    {
                        "kind": reference.kind,
                        "object": reference.object,
                        "detail": reference.detail,
                        "blocking": reference.blocking,
                        "source_table": reference.source_table,
                        "source_measure": reference.source_measure,
                        "depth": reference.depth,
                    }
                    for reference in items
                ]
                for key, items in measure_refs.items()
            },
        )
        save_model_refs(
            conn,
            dataset_id,
            [
                {
                    "table": table,
                    "column": column,
                    "kind": reference.kind,
                    "object": reference.object,
                    "detail": reference.detail,
                    "blocking": reference.blocking,
                    "depth": reference.depth,
                }
                for (table, column), items in references.items()
                for reference in items
            ],
        )
        save_m_queries(conn, dataset_id, m_rows)
        if include_reports:
            own_loader: DefinitionLoader | None = None
            if definition_loader is None:
                own_loader = DefinitionLoader(tokens)
                loader = own_loader
            else:
                loader = definition_loader
            try:
                counters = scan_reports(
                    conn,
                    entries,
                    dataset_id=dataset_id,
                    table_names=[table.table for table in stats.tables],
                    refresh=refresh,
                    max_reports=max_reports,
                    definition_loader=loader,
                    scan_workers=scan_workers,
                    log=log,
                    progress=progress,
                    should_stop=should_stop,
                )
            finally:
                if own_loader is not None:
                    own_loader.close()
            if counters.scanned:
                log(
                    f"Scan report: {counters.scanned} downloaded "
                    f"{counters.fetch_ms / 1000:.1f} s · definition scan "
                    f"{counters.scan_ms / 1000:.1f} s · "
                    f"{counters.workers} worker."
                )
            usage_rows = field_usage(conn, dataset_id)
            report_rows = stored_reports(conn, dataset_id)
            page_rows = stored_report_pages(conn, dataset_id)
            unresolved_rows = stored_unresolved(conn, dataset_id)
            local_measure_rows = report_measures(conn, dataset_id)
            coverage_complete = counters.complete and discovery_complete
            coverage = coverage_text(counters)
        else:
            counters = ScanCounters()
            usage_rows = []
            report_rows = []
            page_rows = {}
            unresolved_rows = []
            local_measure_rows = []
            coverage_complete = False
            coverage = COVERAGE_MODEL_ONLY
        result = build_analysis(
            stats=stats,
            usage_rows=usage_rows,
            model_refs=references,
            reports=report_rows,
            dataset_id=dataset_id,
            dataset_name=dataset_name,
            workspace_id=workspace_id,
            workspace_name=workspace_name,
            method=method,
            report_total=counters.total,
            report_scanned=counters.scanned,
            report_skipped=counters.skipped,
            report_failed=counters.failed,
            coverage_complete=coverage_complete,
            coverage=coverage,
            report_personal=counters.personal,
            report_inaccessible=counters.inaccessible,
            report_app=counters.app,
            unresolved=unresolved_rows,
            measure_refs=measure_refs,
            messages=list(notes),
            relationships=relationships,
            m_queries=m_rows,
            roles=list(metadata.get("roles") or []),
            table_dependencies=dependencies,
            report_pages=page_rows,
            report_measures=local_measure_rows,
            hierarchies=list(metadata.get("hierarchies") or []),
            reports_included=include_reports,
        )
        save_hierarchies(conn, dataset_id, result.hierarchies)
        save_run(
            conn,
            {
                "scan_id": uuid4().hex,
                "dataset_id": dataset_id,
                "workspace_id": workspace_id,
                "dataset_name": dataset_name,
                "started_at": started_at,
                "finished_at": utc_now(),
                "status": "cancelled" if counters.cancelled else "Succeeded",
                "message": "; ".join(result.messages)[:500],
                "report_total": counters.total,
                "report_scanned": counters.scanned,
                "report_skipped": counters.skipped,
                "report_failed": counters.failed,
                "report_unsupported": counters.unsupported,
                "report_personal": counters.personal,
                "report_inaccessible": counters.inaccessible,
                "report_app": counters.app,
                "coverage_complete": 1 if coverage_complete else 0,
                "model_json": model_snapshot(
                    stats,
                    workspace_name,
                    relationships,
                    roles=list(metadata.get("roles") or []),
                    table_dependencies=dependencies,
                ),
                "column_count": len(result.columns),
                "unused_count": len(result.unused),
                "measure_count": len(result.measures),
                "unused_measure_count": len(result.unused_measures),
                "unused_bytes": result.unused_bytes,
                "dataset_bytes": result.dataset_bytes,
                "coverage": coverage,
                "fetch_ms": counters.fetch_ms,
                "scan_ms": counters.scan_ms,
                "scan_workers": counters.workers,
            },
        )
    finally:
        if owns_connection:
            close_quietly(conn)
    log(coverage)
    return result


def _local_report_usage_matches_model(usage: Any, stats: ModelStats) -> bool:
    """True bila minimal satu field report ditemukan di model Desktop aktif."""
    columns = {
        (item.table.casefold(), item.column.casefold())
        for item in stats.columns
    }
    measures = {
        (item.table.casefold(), item.measure.casefold())
        for item in stats.measures
    }
    checked = 0
    matched = 0
    for record in getattr(usage, "records", []) or []:
        if getattr(record, "is_report_measure", False):
            continue
        table = str(getattr(record, "table", "") or "").strip()
        field = str(getattr(record, "field", "") or "").strip()
        if not table or not field:
            continue
        checked += 1
        key = (table.casefold(), field.casefold())
        if key in columns or key in measures:
            matched += 1
    return checked == 0 or matched > 0


def _local_mtime(path: Path) -> str:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(
            timespec="seconds"
        )
    except OSError:
        return ""


def analyze_desktop(
    *,
    port: int,
    catalog: str,
    dataset_id: str,
    dataset_name: str,
    report_path: Path | None = None,
    include_reports: bool = True,
    expected_file_name: str = "",
    session: Any = None,
    log: Log = _silent,
    progress: Progress | None = None,
    should_stop: Callable[[], bool] | None = None,
    client_factory: Callable[[], Any] | None = None,
    definition_loader: Callable[[ReportEntry], ReportDefinition] | None = None,
) -> AnalysisResult:
    """Analisa semantic model dari instance Power BI Desktop lokal (read-only).

    Model dibaca lewat XMLA lokal ``localhost:<port>`` tanpa token. Bila
    ``include_reports`` aktif, satu file ``.pbix`` yang sedang dibuka dipakai
    sebagai definisi report (bukan Fabric downstream).
    """
    started_at = utc_now()
    port = int(port)
    catalog = str(catalog or "").strip()
    name = str(dataset_name or "").strip() or catalog
    log(f"Power BI Desktop: localhost:{port}")
    log(f"Semantic model: {name}")
    log(f"Catalog: {catalog}")
    log("XMLA: connecting to the Desktop semantic model.")
    if client_factory is not None:
        client = client_factory()
    else:
        try:
            client = open_client(port=port, catalog=catalog, interactive=False)
        except XmlaError as exc:
            raise ExtractionError(
                f"Cannot connect to Power BI Desktop at localhost:{port}: {exc}\n"
                "Open the .pbix file in Power BI Desktop, refresh the instance "
                "list, and try again."
            ) from exc

    dependencies: list[dict[str, Any]] = []
    try:
        model = LiveModel(client)
        stats = read_model_stats(client, model=model, log=log)
        metadata = read_model_metadata(model)
        try:
            dependencies = client.query("DISCOVER_CALC_DEPENDENCY")
        except XmlaError as exc:
            log(f"Dependency DMV is not available: {exc}")
    finally:
        client.close()

    if not stats.columns:
        raise ExtractionError(
            f"Semantic model '{name}' on Power BI Desktop localhost:{port} "
            "returned no columns. Open the .pbix file in Power BI Desktop and "
            "try again."
        )

    log(
        f"XMLA: model metadata loaded ({len(stats.columns)} columns, "
        f"{len(stats.measures)} measures)."
    )
    references = model_references(model)
    measure_refs = measure_references(model)
    log(
        f"Model columns: {len(stats.columns)}; measures: {len(stats.measures)}; "
        f"model references: "
        f"{sum(len(items) for items in references.values())} + "
        f"{sum(len(items) for items in measure_refs.values())} measure."
    )
    relationships = list(metadata.get("relationships") or [])
    dependency_counts = relationship_dependency_counts(dependencies)
    for relationship in relationships:
        key_name = str(relationship.get("name") or "")
        relationship["dependent_count"] = dependency_counts.get(key_name, 0)
    m_rows = m_query_rows(
        metadata.get("partitions") or [], metadata.get("expressions") or []
    )
    log(
        f"Model relationships: {len(relationships)}; relationship dependencies: "
        f"{sum(dependency_counts.values())}; M queries/parameters: {len(m_rows)}."
    )

    report_file: Path | None = None
    definition_cache: dict[str, ReportDefinition] = {}
    if include_reports:
        if report_path is None:
            raise ExtractionError(
                "Include report usage needs the .pbix file that is open in "
                "Power BI Desktop. Choose the file or turn off Include report usage."
            )
        report_file, info = validate_desktop_report(
            report_path, expected_name=expected_file_name
        )
        log(f"Report: {report_file}")

        def local_loader(entry: ReportEntry) -> ReportDefinition:
            if "definition" not in definition_cache:
                if definition_loader is not None:
                    definition_cache["definition"] = definition_loader(entry)
                else:
                    definition_cache["definition"] = load_local_pbix_definition(
                        report_file
                    )
            return definition_cache["definition"]

        entry = ReportEntry(
            report_id="local",
            name=report_file.stem,
            workspace_id="",
            report_format=info.report_format or "",
            modified_at=_local_mtime(report_file),
            source="local",
            workspace_name="Power BI Desktop",
        )
        preview_usage = scan_definition(
            local_loader(entry),
            table_names=[table.table for table in stats.tables],
            log=log,
        )
        if not _local_report_usage_matches_model(preview_usage, stats):
            raise ExtractionError(
                f"The selected .pbix '{report_file.name}' does not match the "
                f"open Power BI Desktop model '{name}': none of the report "
                "fields were found in the model. Choose the .pbix that is open "
                "in Power BI Desktop, or turn off Include report usage to "
                "analyze the model only."
            )
        entries = [entry]
        method = "local"
        notes: list[str] = []
        discovery_complete = True
    else:
        entries = []
        method = "local"
        notes = [
            "Reports are not included: the analysis uses only model metadata, "
            "so columns/measures without model references are 'Needs review'."
        ]
        discovery_complete = False
        log(notes[0])

    conn = session if session is not None else connect_memory()
    owns_connection = session is None
    source_label = f"Power BI Desktop localhost:{port}"
    source_file = f"File: {report_file}" if report_file is not None else ""
    try:
        initialize(conn)
        save_columns(conn, dataset_id, stats.columns)
        save_measures(
            conn,
            dataset_id,
            stats.measures,
            {
                key: [
                    {
                        "kind": reference.kind,
                        "object": reference.object,
                        "detail": reference.detail,
                        "blocking": reference.blocking,
                        "source_table": reference.source_table,
                        "source_measure": reference.source_measure,
                        "depth": reference.depth,
                    }
                    for reference in items
                ]
                for key, items in measure_refs.items()
            },
        )
        save_model_refs(
            conn,
            dataset_id,
            [
                {
                    "table": table,
                    "column": column,
                    "kind": reference.kind,
                    "object": reference.object,
                    "detail": reference.detail,
                    "blocking": reference.blocking,
                    "depth": reference.depth,
                }
                for (table, column), items in references.items()
                for reference in items
            ],
        )
        save_m_queries(conn, dataset_id, m_rows)
        if include_reports:
            counters = scan_reports(
                conn,
                entries,
                dataset_id=dataset_id,
                table_names=[table.table for table in stats.tables],
                refresh=True,
                max_reports=None,
                definition_loader=local_loader,
                scan_workers=1,
                log=log,
                progress=progress,
                should_stop=should_stop,
            )
            if counters.scanned:
                log(
                    f"Scan report: {counters.scanned} local definition "
                    f"{counters.scan_ms / 1000:.1f} s."
                )
            usage_rows = field_usage(conn, dataset_id)
            report_rows = stored_reports(conn, dataset_id)
            page_rows = stored_report_pages(conn, dataset_id)
            unresolved_rows = stored_unresolved(conn, dataset_id)
            local_measure_rows = report_measures(conn, dataset_id)
            coverage_complete = counters.complete and discovery_complete
            coverage = coverage_text(counters)
        else:
            counters = ScanCounters()
            usage_rows = []
            report_rows = []
            page_rows = {}
            unresolved_rows = []
            local_measure_rows = []
            coverage_complete = False
            coverage = COVERAGE_MODEL_ONLY
        result = build_analysis(
            stats=stats,
            usage_rows=usage_rows,
            model_refs=references,
            reports=report_rows,
            dataset_id=dataset_id,
            dataset_name=name,
            workspace_id="",
            workspace_name="Power BI Desktop",
            method=method,
            report_total=counters.total,
            report_scanned=counters.scanned,
            report_skipped=counters.skipped,
            report_failed=counters.failed,
            coverage_complete=coverage_complete,
            coverage=coverage,
            report_personal=counters.personal,
            report_inaccessible=counters.inaccessible,
            report_app=counters.app,
            unresolved=unresolved_rows,
            measure_refs=measure_refs,
            messages=list(notes),
            relationships=relationships,
            m_queries=m_rows,
            roles=list(metadata.get("roles") or []),
            table_dependencies=dependencies,
            report_pages=page_rows,
            report_measures=local_measure_rows,
            hierarchies=list(metadata.get("hierarchies") or []),
            reports_included=include_reports,
            source_label=source_label,
            source_file=source_file,
            local_port=port,
            local_catalog=catalog,
        )
        save_hierarchies(conn, dataset_id, result.hierarchies)
        save_run(
            conn,
            {
                "scan_id": uuid4().hex,
                "dataset_id": dataset_id,
                "workspace_id": "",
                "dataset_name": name,
                "started_at": started_at,
                "finished_at": utc_now(),
                "status": "cancelled" if counters.cancelled else "Succeeded",
                "message": "; ".join(result.messages)[:500],
                "report_total": counters.total,
                "report_scanned": counters.scanned,
                "report_skipped": counters.skipped,
                "report_failed": counters.failed,
                "report_unsupported": counters.unsupported,
                "report_personal": counters.personal,
                "report_inaccessible": counters.inaccessible,
                "report_app": counters.app,
                "coverage_complete": 1 if coverage_complete else 0,
                "model_json": model_snapshot(
                    stats,
                    "Power BI Desktop",
                    relationships,
                    roles=list(metadata.get("roles") or []),
                    table_dependencies=dependencies,
                    method=method,
                    source_label=source_label,
                    source_file=source_file,
                    local_port=port,
                    local_catalog=catalog,
                ),
                "column_count": len(result.columns),
                "unused_count": len(result.unused),
                "measure_count": len(result.measures),
                "unused_measure_count": len(result.unused_measures),
                "unused_bytes": result.unused_bytes,
                "dataset_bytes": result.dataset_bytes,
                "coverage": coverage,
                "fetch_ms": counters.fetch_ms,
                "scan_ms": counters.scan_ms,
                "scan_workers": counters.workers,
            },
        )
    finally:
        if owns_connection:
            close_quietly(conn)
    log(coverage)
    return result


def model_snapshot(
    stats: ModelStats,
    workspace_name: str = "",
    relationships: Iterable[dict[str, Any]] | None = None,
    *,
    roles: Iterable[dict[str, Any]] | None = None,
    table_dependencies: Iterable[Mapping[str, Any]] | None = None,
    method: str = "",
    source_label: str = "",
    source_file: str = "",
    local_port: int = 0,
    local_catalog: str = "",
) -> str:
    """JSON ringkas metadata model untuk memulihkan snapshot tanpa XMLA."""
    payload = {
        "model_name": stats.model_name,
        "workspace_name": workspace_name,
        "compatibility_level": stats.compatibility_level,
        "last_update": stats.last_update,
        "segment_bytes": stats.segment_bytes,
        "artifact_bytes": stats.artifact_bytes,
        "note": stats.note,
        "tables": [
            {
                "table": table.table,
                "table_id": table.table_id,
                "column_count": table.column_count,
                "rows": table.rows,
                "size_data_bytes": table.size_data_bytes,
                "size_hierarchy_bytes": table.size_hierarchy_bytes,
                "size_dictionary_bytes": table.size_dictionary_bytes,
                "storage_mode": table.storage_mode,
                "measure_count": table.measure_count,
                "partition_count": table.partition_count,
                "is_hidden": table.is_hidden,
                "data_category": table.data_category,
                "description": table.description,
                "is_calculated_table": table.is_calculated_table,
                "is_calculation_group": table.is_calculation_group,
                "expression": table.expression,
                "lineage_tag": table.lineage_tag,
            }
            for table in stats.tables
        ],
        "relationships": list(relationships or []),
        "roles": list(roles or []),
        "table_dependencies": trim_table_dependencies(table_dependencies),
        "functions": [
            {
                "function_id": item.function_id,
                "name": item.name,
                "expression": item.expression,
                "is_hidden": item.is_hidden,
                "description": item.description,
                "error_message": item.error_message,
                "lineage_tag": item.lineage_tag,
            }
            for item in stats.functions
        ],
    }
    if method:
        payload["method"] = method
    if source_label:
        payload["source_label"] = source_label
    if source_file:
        payload["source_file"] = source_file
    if local_port:
        payload["local_port"] = int(local_port)
    if local_catalog:
        payload["local_catalog"] = local_catalog
    return json.dumps(payload, ensure_ascii=False)


def coverage_text(counters: ScanCounters) -> str:
    parts = [
        f"{counters.total} reports",
        f"{counters.scanned} scanned",
        f"{counters.skipped} from cache",
    ]
    if counters.failed:
        parts.append(f"{counters.failed} failed")
    if counters.inaccessible:
        parts.append(f"{counters.inaccessible} inaccessible")
    if counters.unsupported:
        parts.append(f"{counters.unsupported} RDL format")
    if counters.personal:
        parts.append(f"{counters.personal} personal skipped")
    if counters.app:
        parts.append(f"{counters.app} App skipped")
    if counters.unresolved:
        parts.append(f"{counters.unresolved} field tak terpetakan")
    if counters.incomplete:
        parts.append(f"{counters.incomplete} not scanned")
    if counters.cancelled:
        parts.append("dibatalkan")
    return " · ".join(parts)


# ---------------------------------------------------------------------------
# Ekspor
# ---------------------------------------------------------------------------
def column_rows(result: AnalysisResult) -> list[dict[str, Any]]:
    """Baris ringkas per kolom untuk tree GUI (``analysis`` menyimpan objeknya)."""
    rows: list[dict[str, Any]] = []
    for column in result.columns:
        rows.append(
            {
                "name": column.column.column,
                "type": column.column.column_type,
                "table": column.column.table,
                "data_type": display_data_type(column.column.data_type),
                "size": format_bytes(column.size_bytes),
                "size_bytes": column.size_bytes,
                "status": column.status,
                "uses": column.use_count,
                "direct_refs": len(column.counted_refs),
                "transitive_refs": len(column.transitive_refs),
                "reports": column.report_count,
                "format_string": column.column.format_string,
                "has_error": column.column.has_error,
                "display_folder": column.column.display_folder,
                "reason": column.reason,
                "analysis": column,
            }
        )
    return rows


def measure_rows(result: AnalysisResult) -> list[dict[str, Any]]:
    """Baris ringkas per measure untuk tree GUI (``analysis`` objeknya)."""
    rows: list[dict[str, Any]] = []
    for item in result.measures:
        rows.append(
            {
                "name": item.measure.measure,
                "type": (
                    "measure (hidden)"
                    if item.measure.is_hidden
                    else "measure"
                ),
                "table": item.measure.table,
                "data_type": display_data_type(item.measure.data_type),
                "size": "-",
                "size_bytes": 0,
                "status": item.status,
                "uses": item.use_count,
                "direct_refs": len(item.counted_refs),
                "transitive_refs": len(item.transitive_refs),
                "reports": item.report_count,
                "format_string": item.measure.format_string,
                "has_error": item.measure.has_error,
                "display_folder": item.measure.display_folder,
                "reason": item.reason,
                "analysis": item,
            }
        )
    return rows


def output_file_name(dataset_name: str, dataset_id: str) -> str:
    """Nama file bawaan: ``Analisa_Semantic_Model_<nama>_<id8>.xlsx``."""
    name = re.sub(r'[<>:"/\\|?*]+', " ", str(dataset_name or "")).strip()
    name = re.sub(r"\s+", " ", name) or "Semantic Model"
    suffix = str(dataset_id or "").replace("-", "")[:8]
    return f"Analisa_Semantic_Model_{name}_{suffix}.xlsx"
