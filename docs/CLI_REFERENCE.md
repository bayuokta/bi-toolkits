# CLI Reference

BI Tools ships `bi-tools-cli.exe` (or `python -m cli` from source) with subcommands, plus legacy wrapper scripts at the repository root. All CLI commands read credentials from environment variables or `.env`.

## 1. Credentials and Environment

```powershell
Copy-Item .env.example .env
notepad .env
```

| Variable | Purpose |
|---|---|
| `TENANT_ID` | Microsoft Entra tenant ID or domain. |
| `CLIENT_ID` | Service principal application (client) ID. |
| `CLIENT_SECRET` | Service principal secret. |
| `RLS_USERNAME` | Optional RLS identity username for TSD screenshots. |
| `RLS_ROLES` | Optional comma-separated RLS roles (e.g. `HO,Region`). |

Shell environment values take precedence over `.env`. The service principal needs access to the target workspaces and Fabric APIs; Admin API/Scanner API permissions are not used.

For TSD screenshots from Power BI Service, the identity needs **Build** permission on the dataset and the tenant must allow embed token generation.

### Power BI Desktop instance selection

- One open instance: selected automatically.
- Multiple instances: command stops and lists ports. Choose with `--port` or `--catalog`.
- `--port` is strict; no fallback to another instance.
- Instance labels use the report file name from the Power BI Desktop window title when readable.
- Instances are discovered from both classic installer and Microsoft Store workspace folders.

---

## 2. Command Dispatcher

```powershell
bi-tools-cli --help
bi-tools-cli --version
bi-tools-cli <command> [options]
```

| Command | Description |
|---|---|
| `report` | Extract report metadata from a `.pbix` file or Power BI Service report. |
| `model` | Extract semantic model metadata via XMLA. |
| `tsd` | Render TSD HTML from metadata workbooks. |
| `analyze` | Analyze column sizes and usage across consuming reports. |
| `table-sources` | Map Power BI tables to M source tables across models. |
| `partition` | List partition inventory and refresh partitions. |
| `install-browser` | Download Chromium for TSD screenshots. |
| `compare` | Internal TOM snapshot worker used by the Compare page. |
| `xmla-worker` / `tom-worker` | Internal interactive workers; not intended for direct use. |

Run `bi-tools-cli <command> --help` for the full option list of any subcommand.

---

## 3. Report Metadata

### Local `.pbix`

```powershell
python extract_report_metadata.py --report "path\ke\Report.pbix"
python extract_report_metadata.py --report "path\ke\Report.pbix" --no-model
python extract_report_metadata.py --report "path\ke\Report.pbix" --model-workbook Semantic_Model_Metadata.xlsx
python extract_report_metadata.py --report "path\ke\Report.pbix" --out "outputs\Report_Metadata.xlsx"
python extract_report_metadata.py --report "path\ke\Report.pbix" --extract-to _pbir
```

| Option | Meaning |
|---|---|
| `--report` | Source `.pbix` file (required for local extraction). |
| `--model-workbook` | Semantic model workbook used for field validation. |
| `--no-model` | Skip model validation; fields are marked `TIDAK DIVALIDASI`. |
| `--out` | Output workbook path; default `Report_Metadata.xlsx` in `outputs\`. |
| `--extract-to` | Save extracted `Report/definition` parts to a folder instead of a temporary folder. |

Without `--model-workbook`, BI Tools searches the `--out` folder, then `outputs\`, then the application folder for `Semantic_Model_Metadata.xlsx`.

Supported definitions are PBIR (`Report/definition`) and PBIR-Legacy (`Report/Layout` / `report.json`). Unrecognized formats are rejected with a clear error.

### Power BI Service

```powershell
python extract_report_metadata.py --report-url "https://app.powerbi.com/groups/<workspaceId>/reports/<reportId>"
python extract_report_metadata.py --workspace-id <workspaceId> --report-id <reportId>
python extract_report_metadata.py --workspace-id <workspaceId> --report-id <id1> --report-id <id2> --out "<output folder>"
```

- Use either `--report-url` alone or `--workspace-id` plus one or more `--report-id`.
- Passing multiple `--report-id` values runs batch mode: one output subfolder per report plus `Batch_Summary.xlsx`.
- Service source requires a Fabric service principal and tenant setting **Service principals can call Fabric public APIs** enabled. The app needs Fabric permissions (`Report.ReadWrite.All` or `Item.ReadWrite.All` as applicable) with admin consent.
- `--report-url` cannot be combined with `--workspace-id`/`--report-id`; `--report` cannot be combined with Service options.
- `--extract-to` is only for local `.pbix` sources.

---

## 4. Semantic Model Metadata

Power BI Desktop must be open for local extraction.

```powershell
python extract_model_metadata.py --list-instances
python extract_model_metadata.py --report "path\ke\Report.pbix"
python extract_model_metadata.py --report "path\ke\Report.pbix" --port 59348
python extract_model_metadata.py --report "path\ke\Report.pbix" --catalog "<guid>"
python extract_model_metadata.py --endpoint "powerbi://..." --catalog "Dataset" --report "path\ke\Report.pbix"
python extract_model_metadata.py --no-report
```

| Option | Meaning |
|---|---|
| `--report` | `.pbix` file for report usage columns; required unless `--no-report`. |
| `--out` | Output workbook path; default `Semantic_Model_Metadata.xlsx` in `outputs\`. |
| `--endpoint` | XMLA endpoint (`powerbi://` or `asazure://`) or local host:port. |
| `--catalog` | Catalog/dataset name. Required when multiple instances are open without `--port`, and generally required for Service endpoints. |
| `--port` | Local Power BI Desktop instance port. |
| `--no-report` | Skip report usage columns (thin report/model-only run). |
| `--list-instances` | List open Power BI Desktop instances and exit. |

For cloud XMLA endpoints, a Power BI token is acquired from service principal credentials in `.env` automatically; the endpoint is normalized with workspace encoding and `?readonly` when needed. Never place a token in the connection string as `Password=...`.

---

## 5. TSD Document

```powershell
python extract_tsd.py
python extract_tsd.py --name "Report Uji"
python extract_tsd.py --model Semantic_Model_Metadata.xlsx --final --expand-all
python extract_tsd.py --manual TSD_uji.json --out out\TSD_uji.html
python extract_tsd.py --screenshots --workspace-id <ws> --report-id <id> --rls-roles HO
python extract_tsd.py --screenshots --workspace-id <ws> --report-id <id> --no-auto-install-browser
```

| Option | Meaning |
|---|---|
| `--report` | Report workbook path; default looks for `Report_Metadata.xlsx` in the application/output folder. |
| `--model` | Optional semantic model workbook. |
| `--manual` | Sidecar JSON override file; default `<output name>.json`. |
| `--out` | Output HTML path; default `TSD_<report name>.html` (Service reports include an 8-character report ID suffix). |
| `--name` | Report title/name override. |
| `--draft` / `--final` | Draft shows `TODO` placeholders (default); final hides them. |
| `--expand-all` | Render all expandable panels open. |
| `--template` | Alternative Jinja2 template path. |
| `--screenshots` | Capture page/visual screenshots from Power BI Service. |
| `--workspace-id`, `--report-id` | Service report identifiers (or `PBI_WORKSPACE_ID`/`PBI_REPORT_ID` env vars). |
| `--rls-username`, `--rls-roles` | RLS identity overrides for embed capture. |
| `--screenshot-scope` | `both`, `pages`, or `visuals`. |
| `--screenshot-scale` | `1` or `2`. |
| `--no-mobile-screenshots` | Disable mobile layout capture. |
| `--no-auto-install-browser` | Do not download Chromium automatically. |
| `--no-reveal-bookmarks` | Do not probe bookmarks to reveal hidden visual slicers. |
| `--include-decorative-visuals` | Include decorative visuals in screenshot capture. |
| `--refresh-screenshots` | Force a fresh capture even if cache matches. |

The template is copied from the separate `template-tsd` repository into `templates\tsd.template.html`. Edit the template upstream, not in this repository.

---

## 6. Semantic Model Analysis

```powershell
python analyze_semantic_model.py --workspace-id <workspaceId> --dataset-id <semanticModelId>
python analyze_semantic_model.py --workspace-id <ws> --dataset-id <ds> --list-reports
python analyze_semantic_model.py --workspace-id <ws> --dataset-id <ds> --workspace-only
python analyze_semantic_model.py --workspace-id <ws> --dataset-id <ds> --model-only
python analyze_semantic_model.py --workspace-id <ws> --dataset-id <ds> --refresh --max-reports 20
python analyze_semantic_model.py --workspace-id <ws> --dataset-id <ds> --refresh --scan-workers 4
```

| Option | Meaning |
|---|---|
| `--workspace-id`, `--dataset-id` | Required GUIDs. |
| `--workspace-name`, `--dataset-name` | Optional overrides when live lookup cannot resolve names. |
| `--out` | Output workbook path; default `Analisa_Semantic_Model_<name>_<id8>.xlsx` in `outputs\`. |
| `--workspace-only` | Restrict discovered reports to the model workspace. |
| `--model-only` | Skip report scanning; unreferenced fields become **Needs review**. |
| `--refresh` | Force re-download of all report definitions. |
| `--max-reports` | Maximum newly scanned reports for this run. |
| `--scan-workers` | Concurrent report downloads, 1–4, default 2; falls back automatically on 429. |
| `--list-reports` | Only list reports using the dataset. |

Report discovery uses Fabric REST beta `relations/downstream` only. Cache is SQLite `:memory:` in process; no `--db` option exists. Results are written to the workbook (full workbook with multiple sheets).

---

## 7. Table Sources

```powershell
bi-tools-cli table-sources --workspace-id <ws> --dataset-id <ds>
bi-tools-cli table-sources --workspace-id <ws> --dataset-id <ds1> --dataset-id <ds2> --out outputs\mapping.xlsx
bi-tools-cli table-sources --workspace-id <ws> --all-datasets --json
```

| Option | Meaning |
|---|---|
| `--workspace-id` | Workspace GUID (required). |
| `--dataset-id` | Semantic model GUID; repeat for multiple models. |
| `--all-datasets` | Include every semantic model in the workspace (maximum 100). |
| `--workspace-name`, `--dataset-name` | Optional live-lookup overrides; `--dataset-name` repeats per `--dataset-id`. |
| `--out` | Output workbook path. |
| `--json` | Print JSON result instead of summary table. |
| `--env-file` | Optional `.env` path for credentials. |

Exit codes: `0` success, `1` partial failure (partial workbook may still be written), `2` input/credential error.

---

## 8. Partitions

```powershell
python -m cli partition --workspace-id <ws> --dataset-id <ds> --list
python -m cli partition --workspace-id <ws> --dataset-id <ds> `
  --table "Fact Sales" --partition "Fact Sales 2025" --refresh-type full --yes
python -m cli partition --workspace-id <ws> --dataset-id <ds> `
  --target "Fact Sales|Fact Sales 2025" --yes
```

| Option | Meaning |
|---|---|
| `--workspace-id`, `--dataset-id` | Required workspace/model GUIDs (or resolved names via overrides). |
| `--workspace-name`, `--dataset-name` | Optional name overrides. |
| `--list` | Read-only partition inventory only. |
| `--table`, `--partition` | Target pair; repeat together. |
| `--target` | Alternative `Table|Partition` target; repeatable. |
| `--refresh-type` | `full` (default), `automatic`, `dataOnly`, `clearValues`, `calculate`, `add`, `defragment`, `indexes`. |
| `--yes` | Required for refresh; equivalent to typing `PROCESS`. Without it refresh is rejected. |

Refresh requires XMLA Read Write and write access to the workspace. Use `--list` first to inspect partition state, row counts, and ranges.

---

## 9. Compare Internal Worker

`compare` is an internal child-process command used by the Compare page:

```powershell
bi-tools-cli compare --snapshot-json --endpoint <xmla> --catalog <model>
```

It reads the token/options JSON from stdin and writes a snapshot JSON to stdout. Do not use it as a general comparison CLI; both sides are read and diffed by the server.

---

## 10. Browser Installation

```powershell
bi-tools-cli install-browser
bi-tools-cli install-browser install chromium
```

Without arguments it installs Chromium for Playwright. In the packaged app it invokes the bundled Playwright driver directly (no external Python required). Browser files are stored under `%LOCALAPPDATA%\ms-playwright`, matching runtime capture settings.

---

## 11. Verification Scripts

```powershell
python verify_reference.py --pbix "path\ke\Report.pbix"
python verify_reference.py --pbix "path\ke\Report.pbix" --no-model
```

`verify_reference.py` re-extracts into a temporary folder and compares counts against reference numbers without overwriting tooling workbooks. Exit code `0` matches, `1` differs/incomplete, `2` could not run. If multiple Desktop instances are open, pass `--port`/`--catalog` on re-run.

Developer-only helper scripts:

- `m_query_corpus.py --csv m-query.csv --check` — parser coverage diagnostics (local corpus, not committed).
- `sync_connector_catalog.py` — regenerate `rules\m_connectors.json`.
- `sync_custom_visual_catalog.py` — regenerate `rules\custom_visuals.json`.

---

## 12. Exit Codes and Errors

- CLI commands print actionable errors to stderr without Python tracebacks.
- General convention: `0` success; `1` partial/analysis failure where documented; `2` invalid input or missing credentials/configuration.
- Scripts that use the dispatcher return the subcommand exit code.
- Never pass secrets on the command line; use environment or `.env`.
