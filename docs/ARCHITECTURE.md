# Architecture

This document describes how BI Tools is structured and why. For coding-agent operating rules and test guards, see [`AGENTS.md`](../AGENTS.md). For the web frontend map, see [`web/ARCHITECTURE.md`](../web/ARCHITECTURE.md). For historical decisions and backlog, see [`ARCHITECTURE_CHANGES.md`](ARCHITECTURE_CHANGES.md).

## 1. System Context

BI Tools is a local Windows application with two entry points:

- **`BI Tools.exe` / `python -m server`**: local FastAPI + uvicorn server bound to `127.0.0.1`, serving the static web UI and JSON API.
- **`bi-tools-cli.exe` / `python -m cli`**: command-line interface for extraction, analysis, TSD rendering, table mapping, partition operations, and internal TOM worker snapshots.

The application talks to:

- **Microsoft Entra ID** for OAuth tokens (interactive Microsoft 365 user for the web UI; service principal for the CLI).
- **Power BI Member REST** for live workspace, dataset, report, dashboard, dataflow, and datasource metadata.
- **Microsoft Fabric REST** for report/model definitions (`getDefinition`, `updateDefinition`, create) and item relations (`relations/upstream`, `relations/downstream`, `beta=true`).
- **XMLA / ADOMD** for DMV queries (`DISCOVER_*`, `TMSCHEMA_*`) and DMV row counts.
- **XMLA / TOM** in isolated child processes for partition inventory/refresh, Compare snapshots, and TOM worker export/TMSL serialization (`cli\tom_worker.py`); Backup uses the Fabric API instead.
- **Power BI Service web app via Playwright** for optional TSD screenshots (embed token + RLS).

There is **no server-side deployment and no persistent database**.

## 2. Layering

| Layer | Folder | Responsibility |
|---|---|---|
| Core | `core\` | Pure business logic: extraction, analysis, lineage, TSD, backup/restore, exports, auth clients, REST/XMLA clients. No FastAPI, no Qt, no printing, no `argparse`, no process exit. |
| Server | `server\` | FastAPI app, local security middleware, single-job manager with SSE logs, JSON settings store, presenters, API routers. |
| CLI | `cli\` | Thin `argparse` command wrappers and internal worker entry points. |
| Web | `web\` | Static HTML/CSS/ES modules with no build step and no business logic. |
| Packaging | `packaging\` | PyInstaller onedir spec, Inno Setup script, build script, icon generation. |

Rules of thumb:

- HTTP requests only go through `core\api\transport.py`.
- `core\` must remain UI-agnostic; `server\` must not import `app\` or PySide6; `cli\` must not import `server\`.
- `web\` calls only local API endpoints and never talks to Power BI directly.
- Secrets and tokens stay in process memory; they are not written to logs, settings, cache, or HTML.

## 3. Data Persistence

BI Tools deliberately avoids persistent databases:

- `data\settings.json` — user preferences (credentials placeholders/RLS defaults, UI theme, extraction/storage preferences). Symlinked/fallback path: `%LOCALAPPDATA%\BI Tools\data` when the application folder is read-only.
- `data\server.json` — single-instance runtime marker (port and one-time bootstrap token).
- `outputs\` — generated artifacts: workbooks, TSD HTML + sidecars, analysis exports, lineage images/CSV, backup ZIPs/projects, screenshot cache in `outputs\TSD_assets\`.

The only SQLite connection is `sqlite3.connect(":memory:")` used by the Analysis page to keep one session per dataset (LRU, maximum 3 datasets). It is never written to disk.

## 4. Authentication and Session Model

### Web UI (Microsoft 365 user)

- `core\auth.py::UserSession` uses `azure-identity` (`InteractiveBrowserCredential`) without a client ID.
- Access tokens are kept in process memory. The refresh token cache is stored by `azure-identity` in the OS credential store (`%LOCALAPPDATA%\.IdentityService\bi-tools.nocae`, DPAPI-encrypted).
- **Sign out** deletes the persisted cache and clears workspace/lineage caches.
- XMLA/TOM for the user run in Tk message-loop child processes (`cli\xmla_worker.py`, `cli\tom_worker.py`) because MSOLAP interactive login cannot be pumped from the uvicorn job thread. Workers are cached per endpoint+catalog with a small LRU and an idle timeout.
- Local Desktop XMLA/TOM uses `localhost:<port>` without any token. Analysis Desktop lists open instances from `msmdsrv.exe` ports, reads the `.pbix` path from the parent PBIDesktop command line when available, and falls back to a validated manual `.pbix` choice. Preview/raw metadata reuse the local port and catalog; Model details (TMSL) uses the TOM worker for local Desktop.

### CLI (service principal)

- `ServicePrincipal` reads `TENANT_ID`, `CLIENT_ID`, `CLIENT_SECRET` from the environment or a `.env` file.
- The same principal is used for Fabric API (`https://api.fabric.microsoft.com/.default`), Power BI REST (`https://analysis.windows.net/powerbi/api/.default`), and XMLA endpoints.
- Tokens are refreshed from memory; tokens are never placed in connection strings or command arguments.

### Caching

- `core\workspace_directory.py` caches live workspace lists and datasets per principal with a short TTL (default 300 seconds). Cleared on sign-in/sign-out and `reset_runtime_caches()`.
- `core\item_lineage.py` caches Fabric relation responses, workspace report listings, and datasource responses per principal/workspace/item with the same short TTL; cleared by `clear_item_lineage_cache()` on sign-in/sign-out and server lifecycle reset.
- Report definitions in Analysis are cached per dataset session by report ID + status `ok`; `refresh=True` forces refetch. There is no cross-restart cache.

## 5. Live Data Facades

### Power BI Member REST (`core\powerbi_rest.py`)

`PowerBIClient` uses `core\api\transport.py` and exposes member endpoints only:

- `GET groups` (follows `@odata.nextLink` pagination)
- datasets, reports, dashboards, dataflows per workspace
- dataset/dataflow datasource metadata
- report/dataset metadata used by embed/screenshot flows

No Admin API or Scanner API is used.

### Fabric REST (`core\fabric_api.py`)

`FabricReportClient` handles:

- Report/model `getDefinition` with long-running operation polling (`202` + `Location`, `Retry-After`, `poll_wait`) and base64 part decoding.
- Model definition in TMSL format (`getDefinition?format=TMSL`).
- Backup definition download and restore (`updateDefinition`/create).
- Item relations:
  - `GET workspaces/{ws}/items/{item}/relations/downstream?beta=true`
  - `GET workspaces/{ws}/items/{item}/relations/upstream?beta=true`
- Response shape: `items`, `relations`, `workspaces`.

### XMLA / TOM Isolation

- Server processes use ADOMD only for DMV queries and analysis.
- TOM is loaded only in child processes (`bi-tools-cli.exe` worker commands) because loading TOM and ADOMD in the same process causes `Specified cast is not valid` errors.
- Compare snapshots use `cli\compare.py --snapshot-json` and `TmdlSerializer`/`JsonSerializer`.
- Partition inventory/refresh uses separate child invocations for TOM and DMV row count (`--inventory-json`, `--refresh-json`, `--dmv-json`). Tokens are passed on stdin, never arguments/disk.
- `core\xmla_client.py` clears the shared ADOMD controller cache before connecting and retries once if a stale cache error appears.

## 6. Core Modules

### Extraction and documentation

- `pbix.py` — detects `.pbix` source type (`Report/definition` PBIR vs `Report/Layout` legacy), extracts report parts, handles unblocking/safety checks.
- `legacy_report.py` — normalizes PBIR-Legacy into PBIR folder layout before extraction/usage/TSD.
- `report.py` — builds `Report_Metadata.xlsx` (13 sheets), including pages, visuals, fields, filters, slicers, interactions, hidden flags, position hints, sync slicers, validation.
- `model.py` — reads semantic model metadata via XMLA/TMSCHEMA and builds `Semantic_Model_Metadata.xlsx` (25 sheets), including M lineage, table sources, functions, roles, etc.
- `jobs.py` / `requests.py` — orchestration and validated web/CLI request DTOs (scope, GUIDs, capture options).
- `tsd.py` — builds the TSD template context from workbooks/model data, merges sidecar overrides, renders one self-contained HTML file.
- `pbi_capture\` — embed token + RLS identity, Playwright capture of pages/visuals/mobile layouts, layout hints, bookmark probing, screenshot cache and data URI embedding.

### Semantic model analysis

- `column_stats.py` — VertiPaq DMV parsing: data/hierarchy/dictionary sizes, cardinality, table rows, storage metadata, measures/functions stats.
- `analysis_model.py` / `analysis_deps.py` — result dataclasses, model references, dependency graph, verdict logic.
- `report_usage.py` — scans PBIR/PBIR-Legacy definitions for visual/filter/sort/formatting/visual-calculation/field-parameter usage, report-level measures, custom visuals.
- `analysis_scan.py` - Fabric downstream report discovery for Service (the only Service discovery source), App backing-report classification (shared `app_reports.py` flags/prefix, plus member REST `reports_in_group` lookup for duplicate display names), local `.pbix` definition extraction, definition scans, session cache, coverage accounting.
- `usage_store.py` - in-memory SQLite schema and snapshot serialization for one Analysis session.
- `usage_service.py` - XMLA model load + report scan orchestration for Service (`analyze_dataset`) and Desktop (`analyze_desktop`), coverage text, verdicts, output naming. Desktop analysis connects to `localhost:<port>` without tokens, validates the detected/selected `.pbix` against the Desktop window/model, and reads only that local report.
- `model_health.py` / `best_practice.py` / `report_practice.py` / `report_health` exports — heuristic health findings, Tabular Editor BPA curated rules, PBI Inspector report practice score.
- `analysis_lineage.py` / `analysis_lineage_layout.py` — model column/measure/table lineage graph, M steps, report chains, grouped canvas layout, outline.
- `m_lineage.py` — M expression parser for column source lineage and table-source registry.
- `table_sources.py` / `table_sources_service.py` — maps Power BI tables to M source tables/connectors for one or many models.

### Workspace item lineage

- `core\item_lineage.py` — live workspace item lineage:
  - workspace item listing from member REST (semantic model, report, paginated report, dashboard, dataflow);
  - Fabric relations merge into item/workspace/relation maps;
  - App backing report detection (explicit app flag/prefix `[App]`, or member report-list check for duplicate-name candidates; app reports stay in the graph with `is_app=true`);
  - datasource enrichment via member REST dataset/dataflow datasources (cached, stable `datasource:` IDs, `feeds` edges);
  - BFS upstream/downstream with depth limit 1–15 and `MAX_NODES = 300`;
  - deterministic layered layout (columns/rows) and CSV export with `is_app`.
- Workspace lineage is independent from the Analysis column/measure lineage dialog.

### Comparison, partitions, backup

- `model_compare.py` / `compare_service.py` / `tom_compare.py` / `compare_export.py` — read-only TOM/TMDL snapshot diff, lazy per-item diff, CSV/script export.
- `partition_plan.py` / `partition_service.py` / `tom_client.py` — partition inventory, refresh target validation, TMSL refresh generation, row counts.
- `backup.py` / `pbip_project.py` / `restore.py` — Fabric definition ZIP backup, PBIP assembly from TMDL + report parts, ZIP restore with validation.
- Export modules (`*_export.py`) — reference-template Excel exports for Result, Tables, Reports, Relationships, DAX, M, Unloaded queries, Health, Best Practice, Roles.

## 7. Web Server and API

- `server\app.py::create_app()` builds FastAPI, mounts `web\` through a `NoCacheStatic` wrapper, registers exception handlers, and installs `LocalGuard` (cookie token + Host/Origin checks) when a token is configured.
- `server\runtime.py` implements single-instance detection, port selection, one-time bootstrap token, browser launch, and graceful shutdown.
- `server\jobs.py::JobManager` runs one background job at a time, streams log lines over SSE, supports cancellation, and returns 409 on concurrent submissions.
- `server\settings_store.py` owns `data\settings.json` and one-time migration from legacy QSettings.
- `server\presenters\` contains presentation logic; `server\api\` contains thin route handlers.

Local API endpoint groups are listed in the README and code under `server\api\`. All local endpoints use session cookie authentication and reject HTTP `DELETE`.

## 8. Frontend Architecture

- `web\index.html` contains all views, dialogs, tooltips, and the Lucide SVG sprite.
- `web\app.js` is the entry ES module; helpers live in `web\js\core\`, page modules in `web\js\views\`.
- Page modules are lazily initialized through `web\js\core\nav.js` hooks.
- No React/Vue/Bootstrap/npm/bundler/CDN. Prism is vendored locally for DAX/JSON highlighting; Lucide icons are vendored and referenced through `<use>`.
- IDs for Analysis line/column/measure lineage dialogs use prefix `analysisLineage*`; the workspace Lineage page uses `#view-lineage`, `#lineagePickerDialog`, `#lineageSvg`, etc.
- See `web\ARCHITECTURE.md` for detailed module/state/DOM maps.

## 9. Testing and Guards

- `python -m unittest discover -s tests -t .` runs the unit suite. Some reference tests are skipped unless `.pbix` environment variables are provided.
- `python -m flake8 .` is required and clean.
- `RUN_WEB_SMOKE=1 python -m unittest tests.test_web_smoke` runs Playwright smoke tests against the real server/UI.
- `tests\test_architecture.py` enforces architectural boundaries: no persistent SQLite, no sync/Admin API, no forbidden imports, no HTTP DELETE, static docs/sprite consistency, and live REST/Fabric rules.
- `tests\test_web_icons.py` verifies the Lucide sprite stays in sync with the vendored manifest and all icon references resolve.

## 10. Extension Guidelines

- Add new REST calls to `core\api\transport.py`-based clients, not ad-hoc `requests` usage.
- Validate all web/CLI input through `core\requests.py` or presenters; do not build request kwargs in route handlers.
- Keep new analysis dimensions in `core\` and serialize via presenters; JS must not recompute business verdicts.
- Prefer adding tests alongside the module (`tests\test_<area>.py`) and update `tests\test_architecture.py` when architectural rules change.
- Keep documentation in sync: user-facing behavior → `docs\USER_GUIDE.md`, CLI → `docs\CLI_REFERENCE.md`, architecture → this file, decisions → `docs\ARCHITECTURE_CHANGES.md`.
