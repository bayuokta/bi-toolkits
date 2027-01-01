"""Daftar report pemakai dataset (Fabric downstream) dan scan definisi.

Report candidates diambil dari Fabric REST beta ``relations/downstream`` untuk
dataset yang dianalisa. Tidak ada Admin API dan tidak ada database: cache
definisi report hanya hidup di koneksi SQLite ``:memory:`` milik sesi analisa.
"""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone

from .analysis_common import Log, Progress

import tempfile
import time
import threading
from pathlib import Path
from typing import Any, Callable, Iterable

from .app_reports import (
    APP_ZERO_WIDTH,
    is_app_name,
    looks_like_app,
)
from .fabric_api import (
    DefinitionPart,
    PBIR,
    PBIR_LEGACY,
    FabricReportClient,
    ReportDefinition,
    ServiceReportRef,
)
from .pbix import extract_pbix_definition
from .powerbi_rest import PowerBIClient
from .usage_store import mark_reports_inactive, report_cache, save_report
from .api import ApiError
from .auth import EntraTokens, fabric_provider
from .errors import ExtractionError
from .report_usage import scan_definition
from .xmla_client import XmlaError

SUPPORTED_FORMATS = {PBIR, PBIR_LEGACY}

FORMAT_RDL = "RDL"

PERSONAL_WORKSPACE_TYPES = {"PersonalGroup", "Personal"}

INACCESSIBLE_STATUSES = {401, 403, 404}

INACCESSIBLE_RETRY_HOURS = 24

DEFINITION_POLL_WAIT = 1.0


def _silent(message: str) -> None:
    """Log default: tidak menampilkan apa pun."""


def normalize_report_format(value: Any) -> str:
    """Samakan label format dari REST/Fabric.

    REST memakai ``PBIRLegacy``, Fabric ``_detect_format`` memakai
    ``PBIR-Legacy``; keduanya harus dianggap format yang sama. Nilai kosong
    dikembalikan apa adanya supaya pemanggil bisa mencoba mengunduh definisi
    dan membiarkan isi definisi yang menentukan format sebenarnya.
    """
    text = str(value or "").strip()
    if not text:
        return ""
    key = (
        text.casefold()
        .replace("_", "")
        .replace("-", "")
        .replace(" ", "")
    )
    if key in {"pbirlegacy", "legacy"}:
        return PBIR_LEGACY
    if key.startswith("paginated") or key in {"rdl", "rdlreport"}:
        return FORMAT_RDL
    if key.startswith("pbir"):
        return PBIR
    return text


@dataclass(frozen=True)
class ReportEntry:
    """Satu report yang memakai dataset (belum tentu sudah dianalisa)."""

    report_id: str
    name: str
    workspace_id: str
    report_format: str = ""
    modified_at: str = ""
    source: str = "member"
    workspace_name: str = ""
    workspace_type: str = ""
    app: bool = False

    @property
    def personal(self) -> bool:
        """True untuk report di My Workspace (tidak dapat diakses SP)."""
        if self.workspace_type in PERSONAL_WORKSPACE_TYPES:
            return True
        if self.workspace_type:
            return False
        name = self.workspace_name.casefold()
        return name.startswith("personalworkspace ") or name.startswith(
            "my workspace"
        )

    @property
    def workspace_label(self) -> str:
        name = self.workspace_name or self.workspace_id or "workspace"
        kind = f" ({self.workspace_type})" if self.workspace_type else ""
        return f"{name}{kind}"

    @property
    def is_app(self) -> bool:
        """True untuk report yang berasal dari fitur Power BI App (``[App] …``)."""
        return bool(self.app) or is_app_name(self.name)

    @property
    def supported(self) -> bool:
        """False hanya untuk report RDL/paginated (field tidak bisa dianalisa)."""
        return normalize_report_format(self.report_format) != FORMAT_RDL

    @property
    def label(self) -> str:
        return f"{self.name or self.report_id} ({self.report_id[:8]})"


def _entry_from_downstream(
    item: dict[str, Any],
    *,
    workspace_names: dict[str, str],
    source: str = "fabric-relations",
) -> ReportEntry | None:
    report_id = str(item.get("id") or "").strip()
    if not report_id:
        return None
    item_type = str(item.get("type") or "")
    workspace_id = str(
        item.get("workspaceId")
        or item.get("workspace_id")
        or ""
    ).strip()
    report_format = FORMAT_RDL if item_type == "PaginatedReport" else ""
    return ReportEntry(
        report_id=report_id,
        name=str(item.get("displayName") or item.get("name") or ""),
        workspace_id=workspace_id,
        report_format=report_format,
        modified_at="",
        source=source,
        workspace_name=workspace_names.get(workspace_id, ""),
        app=looks_like_app(item),
    )


def _workspace_member_reports(
    principal: Any,
    workspace_id: str,
    *,
    reports_fetcher: Callable[[str], list[dict[str, Any]]] | None = None,
    log: Log = _silent,
) -> dict[str, dict[str, Any]]:
    """Peta report_id -> baris member REST untuk satu workspace."""
    if reports_fetcher is not None:
        rows = reports_fetcher(workspace_id)
    else:
        client = PowerBIClient(principal, log=log)
        try:
            rows = client.reports_in_group(workspace_id)
        finally:
            client.close()
    mapping: dict[str, dict[str, Any]] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        ident = str(row.get("id") or "").strip().casefold()
        if ident:
            mapping[ident] = row
    return mapping


def _resolve_app_entries(
    principal: Any,
    entries: dict[str, ReportEntry],
    *,
    reports_fetcher: Callable[[str], list[dict[str, Any]]] | None = None,
    log: Log = _silent,
    notes: list[str] | None = None,
) -> dict[str, ReportEntry]:
    """Tandai entry report backing App yang namanya sama dengan report sumber.

    Fabric downstream dapat mengembalikan backing report App dengan
    ``displayName`` yang sama dan tanpa prefix ``[App]``. Untuk kelompok nama
    duplikat di workspace yang sama, daftar report member REST diperiksa:
    report yang di REST bernama ``[App] ...``/ber-flag App atau tidak muncul di
    daftar (padahal duplikatnya muncul) ditandai App.
    """
    resolved = dict(entries)
    grouped: dict[tuple[str, str], list[str]] = {}
    for report_id, entry in resolved.items():
        if entry.is_app or not entry.workspace_id:
            continue
        name = str(entry.name or "").translate(APP_ZERO_WIDTH).strip().casefold()
        if not name:
            continue
        grouped.setdefault((entry.workspace_id, name), []).append(report_id)
    workspaces = sorted(
        {
            workspace_id
            for (workspace_id, _name), ids in grouped.items()
            if len(ids) > 1
        }
    )
    for workspace_id in workspaces:
        try:
            rows = _workspace_member_reports(
                principal,
                workspace_id,
                reports_fetcher=reports_fetcher,
                log=log,
            )
        except Exception as exc:  # noqa: BLE001 - tetap lanjut tanpa penanda
            message = (
                f"App report lookup failed for workspace {workspace_id[:8]}: {exc}"
            )
            if notes is not None:
                notes.append(message)
            log(message)
            continue
        for (group_workspace, _name), ids in grouped.items():
            if group_workspace != workspace_id:
                continue
            present = [ident for ident in ids if ident.casefold() in rows]
            for ident in ids:
                row = rows.get(ident.casefold())
                if (row is not None and looks_like_app(row)) or (
                    row is None and len(ids) > 1 and present
                ):
                    resolved[ident] = replace(resolved[ident], app=True)
    return resolved


@dataclass(frozen=True)
class ReportDiscovery:
    """Hasil pencarian report downstream untuk satu dataset."""

    entries: list[ReportEntry]
    method: str
    notes: list[str]
    complete: bool = True


def discover_reports(
    principal: Any,
    *,
    dataset_id: str,
    workspace_id: str,
    include_other_workspaces: bool = True,
    log: Log = _silent,
    relations_fetcher: Callable[[str, str], dict[str, Any]] | None = None,
    reports_fetcher: Callable[[str], list[dict[str, Any]]] | None = None,
) -> ReportDiscovery:
    """Daftar report downstream langsung sebuah dataset lewat Fabric REST beta.

    Memakai satu-satunya sumber B: ``relations/downstream``. Tidak ada fallback
    Admin API maupun REST publik. Kegagalan API mengembalikan daftar kosong
    dengan ``complete=False`` supaya pemanggil tidak mengklaim kolom aman
    dihapus dari cakupan parsial.
    """
    notes: list[str] = []
    try:
        if relations_fetcher is not None:
            data = relations_fetcher(workspace_id, dataset_id)
        else:
            tokens = EntraTokens(principal)
            client = FabricReportClient(fabric_provider(tokens), log=log)
            try:
                data = client.get_downstream_relations(workspace_id, dataset_id)
            finally:
                client.close()
        if not isinstance(data, dict):
            raise ExtractionError(
                "The Fabric downstream relations response is not a JSON object."
            )
    except Exception as exc:  # noqa: BLE001 - jangan hentikan analisa model
        message = f"Fabric downstream report discovery failed: {exc}"
        notes.append(message)
        log(message)
        return ReportDiscovery([], "fabric-downstream", notes, complete=False)

    workspace_names: dict[str, str] = {}
    for row in data.get("workspaces") or []:
        if not isinstance(row, dict):
            continue
        wid = str(row.get("id") or row.get("objectId") or "").strip()
        name = str(row.get("displayName") or row.get("name") or "")
        if wid:
            workspace_names[wid] = name

    items: dict[str, dict[str, Any]] = {}
    for row in data.get("items") or []:
        if isinstance(row, dict):
            item_id = str(row.get("id") or "").strip().casefold()
            if item_id:
                items[item_id] = row

    dataset_key = str(dataset_id or "").strip().casefold()
    direct_ids: set[str] = set()
    for row in data.get("relations") or []:
        if not isinstance(row, dict):
            continue
        dependent = str(row.get("dependentOnItemId") or "").strip().casefold()
        if dependent != dataset_key:
            continue
        item_id = str(row.get("itemId") or "").strip().casefold()
        if item_id:
            direct_ids.add(item_id)

    entries: dict[str, ReportEntry] = {}
    for item_id in direct_ids:
        item = items.get(item_id)
        if not item:
            continue
        entry = _entry_from_downstream(item, workspace_names=workspace_names)
        if entry is None:
            continue
        if entry.report_format == FORMAT_RDL and str(item.get("type")) != "PaginatedReport":
            continue
        if (
            not include_other_workspaces
            and workspace_id
            and entry.workspace_id.casefold() != str(workspace_id).casefold()
        ):
            continue
        # Hanya report; Model/Dashboard/tipe Fabric lain tidak dipindai.
        if str(item.get("type") or "") not in ("Report", "PaginatedReport"):
            continue
        entries.setdefault(entry.report_id, entry)

    resolved = _resolve_app_entries(
        principal,
        entries,
        reports_fetcher=reports_fetcher,
        log=log,
        notes=notes,
    )
    ordered = sorted(
        resolved.values(), key=lambda item: (item.name.casefold(), item.report_id)
    )
    return ReportDiscovery(ordered, "fabric-downstream", notes, complete=True)


@dataclass
class ScanCounters:
    total: int = 0
    scanned: int = 0
    skipped: int = 0
    failed: int = 0
    unsupported: int = 0
    personal: int = 0
    inaccessible: int = 0
    app: int = 0
    unresolved: int = 0
    cancelled: bool = False
    incomplete: int = 0
    fetch_ms: int = 0
    scan_ms: int = 0
    workers: int = 1

    @property
    def complete(self) -> bool:
        """True bila semua report yang bisa dianalisa sudah dipindai.

        Report di My Workspace (personal) dan RDL tidak dihitung karena
        memang tidak bisa dianalisa; report inaccessible tetap menghalangi.
        """
        return (
            not self.cancelled
            and self.failed == 0
            and self.inaccessible == 0
            and self.unresolved == 0
            and self.incomplete == 0
        )


def scan_reports(
    conn: Any,
    entries: list[ReportEntry],
    *,
    dataset_id: str,
    table_names: Iterable[str],
    refresh: bool = False,
    max_reports: int | None = None,
    definition_loader: Callable[[ReportEntry], ReportDefinition] | None = None,
    scan_workers: int = 1,
    log: Log = _silent,
    progress: Progress | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> ScanCounters:
    """Unduh + scan report yang baru/berubah, simpan ke SQLite sesi.

    Cache hanya hidup di koneksi :memory: milik sesi: report yang sudah
    berstatus ``ok`` tidak diunduh ulang kecuali ``refresh=True``. Report yang
    ditolak 401/403/404 dicatat ``inaccessible`` dan tidak dicoba ulang selama
    ``INACCESSIBLE_RETRY_HOURS`` kecuali ``refresh=True``.

    ``scan_workers`` > 1 mengunduh definisi beberapa report sekaligus.
    Penulisan SQLite, log, progress, dan urutan hasil tetap di thread utama.
    ``max_reports`` membatasi jumlah unduhan yang dijadwalkan, termasuk yang
    di-prefetch.
    """
    counters = ScanCounters(total=len(entries))
    cache = {} if refresh else report_cache(conn, dataset_id)
    names = [str(item) for item in table_names if item]
    if definition_loader is None:
        raise ExtractionError(
            "The report definition loader is not available for this analysis."
        )
    loader = definition_loader
    workers = max(1, min(4, int(scan_workers or 1)))
    counters.workers = workers
    executor = ThreadPoolExecutor(max_workers=workers) if workers > 1 else None
    prefetch: list[tuple[str, Future]] = []
    prefetch_index = 0
    concurrency_ok = True
    processed = 0

    def budget_left() -> bool:
        if max_reports is None:
            return True
        return processed + len(prefetch) + 1 < max_reports

    def should_fetch(candidate: ReportEntry) -> bool:
        if not budget_left():
            return False
        if candidate.is_app:
            return False
        if not candidate.supported:
            return False
        cached = cache.get(candidate.report_id)
        if cached and not refresh and cached.get("status") == "ok":
            return False
        if (
            cached
            and not refresh
            and cached.get("status") == "inaccessible"
            and _recently_scanned(cached.get("scanned_at"))
        ):
            return False
        return True

    def fill_prefetch(start: int) -> None:
        nonlocal prefetch_index
        if executor is None or not concurrency_ok:
            return
        if prefetch_index < start:
            prefetch_index = start
        while (
            len(prefetch) < max(1, workers - 1)
            and prefetch_index < len(entries)
            and budget_left()
        ):
            candidate = entries[prefetch_index]
            prefetch_index += 1
            if should_fetch(candidate):
                prefetch.append(
                    (candidate.report_id, executor.submit(loader, candidate))
                )

    def take_future(entry: ReportEntry) -> Future | None:
        for position, (report_id, future) in enumerate(prefetch):
            if report_id == entry.report_id:
                prefetch.pop(position)
                return future
        return None

    def drop_future(entry: ReportEntry) -> None:
        for position, (report_id, future) in enumerate(prefetch):
            if report_id == entry.report_id:
                prefetch.pop(position)
                future.cancel()
                return

    def cancel_prefetch() -> None:
        while prefetch:
            _report_id, future = prefetch.pop()
            future.cancel()

    for index, entry in enumerate(entries, start=1):
        if should_stop is not None and should_stop():
            counters.cancelled = True
            log("Analysis stopped at user request.")
            break
        fill_prefetch(index)
        if entry.is_app:
            save_report(
                conn,
                report_id=entry.report_id,
                workspace_id=entry.workspace_id,
                workspace_name=entry.workspace_name,
                dataset_id=dataset_id,
                name=entry.name,
                report_format=entry.report_format,
                modified_at=entry.modified_at,
                status="app",
                message=(
                    "Skipped: the report comes from the Power BI App feature "
                    "([App] ...); the source report is already analyzed."
                ),
            )
            counters.app += 1
            continue
        cached = cache.get(entry.report_id)
        if cached and not refresh and cached.get("status") == "ok":
            counters.skipped += 1
            continue
        if (
            cached
            and not refresh
            and cached.get("status") == "inaccessible"
            and _recently_scanned(cached.get("scanned_at"))
        ):
            counters.inaccessible += 1
            log(
                f"[{index}/{counters.total}] {entry.label} skipped "
                "(inaccessible; retry after cooldown)."
            )
            continue
        if not entry.supported:
            save_report(
                conn,
                report_id=entry.report_id,
                workspace_id=entry.workspace_id,
                workspace_name=entry.workspace_name,
                dataset_id=dataset_id,
                name=entry.name,
                report_format=FORMAT_RDL,
                modified_at=entry.modified_at,
                status="unsupported",
                message=(
                    "RDL/paginated reports are not field-analyzed "
                    "(the definition is not PBIR/PBIR-Legacy)."
                ),
            )
            counters.unsupported += 1
            continue
        if max_reports is not None and processed >= max_reports:
            remaining = counters.total - index + 1
            counters.incomplete = max(counters.incomplete, remaining)
            log(
                f"Report limit {max_reports} reached; {remaining} reports were not "
                "scanned, so unreferenced columns are 'Needs review'."
            )
            break
        if progress is not None:
            progress(index, counters.total, entry.name)
        log(f"[{index}/{counters.total}] {entry.label} ({entry.report_format})")
        future = take_future(entry)
        try:
            fetch_started = time.perf_counter()
            if future is None:
                definition = loader(entry)
            else:
                definition = future.result()
            counters.fetch_ms += int((time.perf_counter() - fetch_started) * 1000)
            scan_started = time.perf_counter()
            usage = scan_definition(definition, table_names=names, log=log)
            counters.scan_ms += int((time.perf_counter() - scan_started) * 1000)
        except ApiError as exc:
            status_code = int(getattr(exc, "status_code", 0) or 0)
            if status_code == 429 and concurrency_ok:
                concurrency_ok = False
                cancel_prefetch()
            message = str(exc).splitlines()[0][:300]
            if status_code in INACCESSIBLE_STATUSES:
                save_report(
                    conn,
                    report_id=entry.report_id,
                    workspace_id=entry.workspace_id,
                    workspace_name=entry.workspace_name,
                    dataset_id=dataset_id,
                    name=entry.name,
                    report_format=entry.report_format,
                    modified_at=entry.modified_at,
                    status="inaccessible",
                    message=(
                        f"HTTP {status_code} saat getDefinition; "
                        f"workspace {entry.workspace_label}. {message}"
                    )[:400],
                )
                counters.inaccessible += 1
                log(
                    f"  INACCESSIBLE (HTTP {status_code}, "
                    f"{entry.workspace_label})"
                )
            else:
                save_report(
                    conn,
                    report_id=entry.report_id,
                    workspace_id=entry.workspace_id,
                    workspace_name=entry.workspace_name,
                    dataset_id=dataset_id,
                    name=entry.name,
                    report_format=entry.report_format,
                    modified_at=entry.modified_at,
                    status="failed",
                    message=f"HTTP {status_code}: {message}"[:300],
                )
                counters.failed += 1
                log(f"  FAILED: HTTP {status_code}: {message[:150]}")
            processed += 1
            continue
        except (ExtractionError, XmlaError) as exc:
            message = str(exc).splitlines()[0][:300]
            save_report(
                conn,
                report_id=entry.report_id,
                workspace_id=entry.workspace_id,
                workspace_name=entry.workspace_name,
                dataset_id=dataset_id,
                name=entry.name,
                report_format=entry.report_format,
                modified_at=entry.modified_at,
                status="failed",
                message=message,
            )
            counters.failed += 1
            log(f"  FAILED: {message}")
            processed += 1
            continue
        except Exception as exc:  # noqa: BLE001 - jangan hentikan analisa
            message = f"{type(exc).__name__}: {exc}"[:300]
            save_report(
                conn,
                report_id=entry.report_id,
                workspace_id=entry.workspace_id,
                workspace_name=entry.workspace_name,
                dataset_id=dataset_id,
                name=entry.name,
                report_format=entry.report_format,
                modified_at=entry.modified_at,
                status="failed",
                message=message,
            )
            counters.failed += 1
            log(f"  FAILED: {message}")
            processed += 1
            continue

        if usage.report_format not in SUPPORTED_FORMATS:
            message = "; ".join(usage.unresolved) or (
                f"Unrecognized definition format: {usage.report_format or '(empty)'}"
            )
            save_report(
                conn,
                report_id=entry.report_id,
                workspace_id=entry.workspace_id,
                workspace_name=entry.workspace_name,
                dataset_id=dataset_id,
                name=entry.name,
                report_format=usage.report_format or entry.report_format,
                modified_at=entry.modified_at,
                status="failed",
                message=message[:300],
            )
            counters.failed += 1
            processed += 1
            log(f"  FAILED: {message[:180]}")
            continue

        save_report(
            conn,
            report_id=entry.report_id,
            workspace_id=entry.workspace_id,
            workspace_name=entry.workspace_name,
            dataset_id=dataset_id,
            name=entry.name,
            report_format=entry.report_format,
            modified_at=entry.modified_at,
            status="ok",
            usage=usage,
            message="; ".join(usage.unresolved[:3]),
        )
        counters.scanned += 1
        counters.unresolved += len(usage.unresolved)
        processed += 1

    cancel_prefetch()
    if executor is not None:
        executor.shutdown(wait=True, cancel_futures=True)
    if entries:
        mark_reports_inactive(
            conn, dataset_id, [entry.report_id for entry in entries]
        )
    if counters.incomplete == 0 and not counters.cancelled:
        analyzed = (
            counters.scanned
            + counters.skipped
            + counters.failed
            + counters.unsupported
            + counters.personal
            + counters.app
            + counters.inaccessible
        )
        counters.incomplete = max(0, counters.total - analyzed)
    return counters


def _recently_scanned(
    value: Any, hours: int = INACCESSIBLE_RETRY_HOURS
) -> bool:
    """True bila ``scanned_at`` masih di dalam cooldown retry."""
    text = str(value or "")
    if not text:
        return False
    try:
        stamp = datetime.fromisoformat(text)
    except ValueError:
        return False
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - stamp < timedelta(hours=hours)


DEFINITION_POLL_WAIT = 1.0


def definition_from_folder(folder: Path) -> ReportDefinition:
    """Bangun ReportDefinition dari folder PBIR hasil ekstraksi."""
    parts: list[DefinitionPart] = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        parts.append(
            DefinitionPart(
                "definition/" + path.relative_to(folder).as_posix(),
                path.read_bytes(),
            )
        )
    paths = {part.path for part in parts}
    report_format = PBIR if any(
        path.startswith("definition/pages/") for path in paths
    ) else PBIR_LEGACY
    return ReportDefinition(report_format=report_format, parts=tuple(parts))


def load_local_pbix_definition(pbix_path: Path) -> ReportDefinition:
    """Ekstrak definisi report dari .pbix lokal (PBIR atau PBIR-Legacy)."""
    with tempfile.TemporaryDirectory(prefix="bi-tools-local-report-") as temporary:
        folder = extract_pbix_definition(pbix_path, Path(temporary) / "report")
        return definition_from_folder(folder)


class DefinitionLoader:
    """Unduh definisi report dengan satu klien Fabric per thread.

    Sesi ``requests`` tidak dijamin aman dipakai banyak thread sekaligus, jadi
    setiap worker mendapat kliennya sendiri. Dengan satu worker, objek ini tetap
    memakai ulang satu sesi untuk seluruh scan (menghindari handshake TLS per
    report). ``poll_wait`` tetap 1 dtk: polling lebih rapat membuat Fabric
    mengirim ``Retry-After``/throttling sehingga totalnya justru jauh lebih lama
    (diukur: 24-37 dtk/report untuk poll 0,35 dtk vs 6-12 dtk untuk 1 dtk).
    """

    def __init__(self, tokens: EntraTokens) -> None:
        self._tokens = tokens
        self._local = threading.local()
        self._clients: list[FabricReportClient] = []
        self._lock = threading.Lock()

    def __call__(self, entry: ReportEntry) -> ReportDefinition:
        client = getattr(self._local, "client", None)
        if client is None:
            client = FabricReportClient(
                fabric_provider(self._tokens),
                poll_wait=DEFINITION_POLL_WAIT,
                log=_silent,
            )
            self._local.client = client
            with self._lock:
                self._clients.append(client)
        service = ServiceReportRef.from_ids(entry.workspace_id, entry.report_id)
        return client.get_report_definition(service)

    def close(self) -> None:
        with self._lock:
            clients = list(self._clients)
            self._clients.clear()
        for client in clients:
            client.close()
        self._local = threading.local()


def _fetch_definition(
    tokens: EntraTokens, entry: ReportEntry
) -> ReportDefinition:
    """Unduh satu definisi report (tanpa cache sesi; dipakai pemanggil luar)."""
    loader = DefinitionLoader(tokens)
    try:
        return loader(entry)
    finally:
        loader.close()
