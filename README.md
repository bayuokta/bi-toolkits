# BI Tools

**Power BI metadata, documentation, lineage, and model governance toolkit for Windows.**

BI Tools is a local-first Windows application that turns Power BI reports and semantic models into structured Excel metadata, Confluence-ready Technical Specification Design (TSD) documents, usage and size analysis, item lineage, model comparisons, and backup/restore packages.

It runs as a local web application on `127.0.0.1` and ships with a command-line interface for automation and CI use. Nothing is deployed to a server, and no persistent database is created.

---

## Why BI Tools

| Area | What it gives you |
|---|---|
| **Report & model metadata** | Extract report pages, visuals, fields, filters, interactions, slicers, measures, columns, relationships, partitions, and M expressions into Excel. |
| **TSD documentation** | Generate a single self-contained HTML document from the metadata workbooks, including optional page/visual screenshots from Power BI Service. |
| **Semantic model analysis** | Analyze Service workspaces or the open Power BI Desktop instance; measure VertiPaq sizes, map report usage, and classify columns/measures as `Unused`, `Used`, `Must keep`, or `Needs review`. |
| **Lineage** | Explore workspace item lineage across semantic models, reports, paginated reports, dashboards, dataflows, and datasources. |
| **Column & measure lineage** | Inspect model dependencies, M query steps, report visuals, filters, sorting, RLS/OLS, field parameters, and calculated objects in graph or outline view. |
| **Table sources** | Map Power BI tables to their M source tables and connectors across one or many semantic models. |
| **Compare models** | Compare two semantic models (Service or Desktop) using exact TOM/TMDL definitions without changing either model. |
| **Backup & Restore** | Back up definitions through Fabric APIs as restore-ready ZIPs or PBIP projects, and restore them to a workspace with validation and confirmation. |
| **Partitions** | Inspect partition inventories and refresh selected partitions through XMLA/TOM with explicit confirmation. |

---

## How It Works

- **Local web UI**: a FastAPI/uvicorn server binds only to `127.0.0.1`, opens the browser, and serves static HTML/CSS/ES modules with no frontend build step.
- **Live metadata**: workspaces, datasets, and reports are resolved live from Power BI Member REST. Report usage uses Fabric REST beta relations. Result sets and caches live in memory with short TTLs.
- **Read-only by default**: model and report analysis never modifies artifacts. The only write paths are partition refresh (XMLA/TOM, confirmed with `PROCESS`) and Restore (Fabric `updateDefinition`/create after validation and confirmation).
- **No persistent database**: the only SQLite store is an in-memory `:memory:` session for the Analysis page (LRU, maximum 3 datasets). Settings and run outputs are written only as JSON/XLSX/HTML/PNG/CSV files.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full architecture and module map.

---

## Requirements

- **OS**: Windows (the packaged app includes DLLs for ADOMD and TOM).
- **Power BI Desktop**: required for local `.pbix` model extraction and the Desktop source tab in Analysis.
- **Power BI access**:
  - Web app: a Microsoft 365 account with access to the target workspaces.
  - CLI: a service principal configured through environment variables or `.env` with access to the target workspaces and Fabric APIs.
- **Premium/PPU/Fabric capacity with XMLA Read** for DMV-based column/partition analysis. Partition refresh additionally needs XMLA Read Write.
- **Playwright Chromium** (optional) for TSD screenshots from Power BI Service. The packaged app can download it automatically on first capture, or via `bi-tools-cli install-browser`.

---

## Quick Start

### Option 1 — Packaged Windows app

Download the latest installer or portable ZIP from the [releases page](https://github.com/bayuokta/bi-toolkits/releases/latest).

- `BITools-Setup-<version>.exe` — per-user installer (no UAC required by default).
- `BITools-<version>-portable.zip` — extract and run `BI Tools.exe`.

The package contains two executables:

- `BI Tools.exe` — starts the local web interface.
- `bi-tools-cli.exe` — command-line interface.

### Option 2 — Run from source

```powershell
python -m pip install -r requirements.txt
python -m server
```

Open the URL printed by the server. To start without opening a browser:

```powershell
python -m server --no-browser --port 8800
```

### CLI example

```powershell
bi-tools-cli report --report "path\to\Report.pbix" --out "outputs\Report_Metadata.xlsx"
bi-tools-cli analyze --workspace-id <workspaceId> --dataset-id <semanticModelId>
bi-tools-cli table-sources --workspace-id <workspaceId> --dataset-id <semanticModelId>
```

When running from source, the same commands are available through `python extract_report_metadata.py`, `python analyze_semantic_model.py`, etc.

---

## Web Interface

| Page | Purpose |
|---|---|
| **Model analysis** | Column/measure size and usage analysis, health checks, best-practice rules, roles, relations, DAX/M queries, and lineage dialogs. |
| **Table sources** | Multi-model mapping of Power BI tables to M source tables/connectors, searchable and exportable to XLSX. |
| **Compare model** | Read-only TOM/TMDL comparison between two Service or Desktop semantic models. |
| **Partitions** | Partition inventory, row counts, ranges, and confirmed refresh via XMLA/TOM. |
| **Generate TSD** | One-page workflow: extract workbooks, capture screenshots, and render the TSD HTML document. |
| **Lineage** | Workspace item lineage with upstream/downstream graph, app-report badges, datasource nodes, and CSV/SVG/PNG export. |
| **Backup and Restore** | Fabric definition backup (ZIP or PBIP projects) and validated restore. |
| **Settings** | Microsoft 365 sign-in, RLS defaults, extraction preferences, interface theme, and update check. |

Detailed page behavior, buttons, and limitations are documented in [docs/USER_GUIDE.md](docs/USER_GUIDE.md).

---

## CLI Overview

| Command | Purpose |
|---|---|
| `report` | Extract report metadata from a `.pbix` file or Power BI Service report URL/IDs. |
| `model` | Extract semantic model metadata via XMLA. |
| `tsd` | Render the TSD HTML document from metadata workbooks. |
| `analyze` | Analyze column sizes and usage across reports consuming a semantic model. |
| `table-sources` | Map tables to M source tables for one or many models. |
| `partition` | List partitions or refresh selected partitions via XMLA/TOM. |
| `install-browser` | Download Chromium for TSD screenshots (default: `install chromium`). |

Full examples, arguments, environment variables, and exit codes are in [docs/CLI_REFERENCE.md](docs/CLI_REFERENCE.md).

---

## Configuration & Security

- **Web sign-in**: Microsoft 365 account through the browser. Access tokens stay in process memory; the refresh token is persisted only in the OS credential cache (`azure-identity`, DPAPI-protected). **Sign out** removes it.
- **CLI credentials**: `TENANT_ID`, `CLIENT_ID`, `CLIENT_SECRET` from the environment or `.env`; shell values take precedence.
- **Settings**: stored in `data\settings.json` (fallback `%LOCALAPPDATA%\BI Tools\data`). Session selections (workspace/report/dataset/Desktop instance) are cleared on every server start.
- **Outputs**: generated files go to `outputs\` beside the executable or repository root; when that folder is read-only, `%LOCALAPPDATA%\BI Tools\outputs` is used.
- **HTTP policy**: HTTP `DELETE` is forbidden for all APIs; clear/cancel operations use `POST`.
- **No automatic updates or installs**: the update badge only links to the release page.

See [docs/SECURITY_AND_COMPLIANCE.md](docs/SECURITY_AND_COMPLIANCE.md) and [SECURITY.md](SECURITY.md) for details.

---

## Known Limitations

- Subscription reports, data alerts, Excel/ad-hoc usage, Q&A, and end-user personalization are not detected.
- Paginated/RDL reports are listed or skipped as unsupported, not analyzed at field level.
- Power BI App backing reports are skipped for report-usage analysis (shown as **Apps** and counted as `App skipped` in coverage). Reports in My Workspace are not excluded separately.
- No delete actions are provided for model objects; verdicts are recommendations only.
- Lineage relationship coverage depends on the Fabric REST beta `relations` endpoints and what the signed-in account can access.
- Packaged executables are not code-signed, so SmartScreen or Windows 11 Smart App Control may block them until allowed by policy.

---

## Development

```powershell
python -m unittest discover -s tests -t .
python -m flake8 .
$env:RUN_WEB_SMOKE = "1"; python -m unittest tests.test_web_smoke
```

Contributor setup, optional test environments, packaging, and release steps are documented in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md). Coding-agent rules and repository conventions live in [AGENTS.md](AGENTS.md).

---

## Documentation

| Document | Audience | Content |
|---|---|---|
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | Users | Detailed web UI workflows, features, and limitations |
| [docs/CLI_REFERENCE.md](docs/CLI_REFERENCE.md) | Users / automation | Commands, options, environment variables, exit behavior |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Maintainers / agents | System architecture, data flows, modules, API usage, caching |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | Contributors | Local setup, tests, packaging, branching, releases |
| [docs/ARCHITECTURE_CHANGES.md](docs/ARCHITECTURE_CHANGES.md) | Maintainers | Decision log and backlog for architecture changes |
| [web/ARCHITECTURE.md](web/ARCHITECTURE.md) | Frontend maintainers | Web module map and DOM conventions |
| [docs/SECURITY_AND_COMPLIANCE.md](docs/SECURITY_AND_COMPLIANCE.md) | Security / IT | Data handling, permissions, compliance notes |
| [CHANGELOG.md](CHANGELOG.md) | Everyone | Release history |
| [AGENTS.md](AGENTS.md) | Coding agents | Operating rules, file map, test guards |

---

## License

[Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for the copyright notice. Third-party components remain under their own licenses listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
