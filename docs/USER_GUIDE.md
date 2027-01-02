# User Guide

This guide covers the BI Tools web interface. The UI is English-only. For CLI usage, see [`CLI_REFERENCE.md`](CLI_REFERENCE.md).

## 1. Signing In and Preferences

### Picker Lists and Lazy Loading

All workspace, semantic model, report, Desktop instance, and other selection lists load lazily when their dropdown is opened:

- If a list is empty, failed earlier, or stale, it refreshes automatically; cached options remain visible while the refresh runs.
- When not signed in, the popup shows a clear hint such as “Sign in from Settings…” and a **Refresh list** action; after signing in, reopening the dropdown or pressing **Refresh list** loads the data again.
- **Refresh list** in the popup footer forces a manual reload for that dropdown.
- Dependent pickers refresh automatically when their parent selection changes (e.g. choose a workspace, then open Semantic model or Report).
- Result/action buttons use specific verbs: **Load inventory**, **Refresh lineage**, **Refresh metadata**, **Rebuild document**. There are no generic Reload buttons beside input pickers.


Open **Settings** first:

1. Enter your tenant ID if required and click **Sign in with Microsoft 365**.
2. Configure default RLS username/roles if you capture screenshots for RLS-enabled datasets.
3. Choose theme/motion and whether BI Tools checks GitHub releases on startup.

Session selections (workspace, report, dataset, Desktop instance) are cleared when the server restarts. Saved preferences live in `data\settings.json` (or `%LOCALAPPDATA%\BI Tools\data\settings.json` when the application folder is read-only).

The update badge only links to the latest GitHub release. BI Tools never downloads or installs updates automatically.

---

## 2. Generate TSD

**Generate TSD** is a single-page workflow with one primary action.

### Source and scope

- **Service**: choose **Model workspace** and **Report workspace** independently. Selecting a report fills the report name and automatically selects the catalog only if the report dataset is found in the selected model workspace. Reports can use datasets from another workspace.
- **Desktop**: choose a `.pbix` file using the server-side file browser. Source type is detected automatically:
  - local model → **Report + semantic model** or single-scope extraction;
  - live connection → report-only extraction.
- If exactly one Power BI Desktop instance is open it is selected automatically; if multiple are open, choose one explicitly.

Supported report definitions are **PBIR** and **PBIR-Legacy** (`report.json`). Legacy definitions are normalized automatically. Paginated (RDL) reports are marked and not extracted.

### Options

- The page is organized as a **Source** card, a **Steps** card (three stages), and a single right rail card **What will happen** that switches to the plan (steps + output folder) or the result (stats, files, output folder). A **More** menu offers **Rebuild document** and **Open output folder**.
- **Screenshots** are enabled by default for a single Service report with a switch in Step 2; the **Settings** button opens the screenshot drawer.
- **Workbooks only** mode, extraction scope, and **Extract several reports** batch mode are in Step 1.
- The **Document settings** drawer contains report name, document date, file name, template, draft/expand options, manual context JSON, and optional workbook overrides.
- The **Screenshot settings** drawer contains capture scope and scale, RLS status/user/roles, mobile layout, decorative visuals, debug browser, automatic Chromium download, and the screenshot cache.
- Batch extraction supports 2–25 reports from a single workspace and dataset. The model is extracted once; each report goes to `<output>\<name>_<8-char-id>\Report_Metadata.xlsx`, with `Batch_Summary.xlsx` at the root. A failed report is recorded in the summary without stopping the batch.

### Output and phases

- Progress phases: **Report & model**, **Screenshots**, **TSD document**.
- The TSD HTML is self-contained (inline CSS/images, no JavaScript) and ready to paste into Confluence.
- **Rebuild document** re-renders HTML and sidecar from existing workbooks without re-extraction.
- **Clear cache** removes screenshot cache only for the selected report under `outputs\TSD_assets\<name>_<id8>\`.

### Manual context (sidecar)

Manual fields are stored in a sidecar JSON next to the output HTML (`<output name>.json`). It stores overrides only, so regenerating does not erase them. Page/visual overrides use `page_id`/`visual_id`.

Manual keys include `document.*` and `report.*` for document metadata, signatories, and narrative. The form only writes `meta.draft`, `meta.expand_all`, and `report.name` when explicitly set; empty form values do not overwrite sidecar values.

### TSD rendering notes

- Without a model workbook, model sections show empty states rather than invented data.
- Hidden pages and hidden visuals are marked from workbook `is_hidden` fields.
- Table source names and source column names in section 2.2.1.x come from the M lineage parser, including incremental refresh policy expressions.
- Filters without a filter definition are skipped; empty values render as `-`.
- Custom column logic is populated only for calculated columns and M-created columns (`Table.AddColumn`, duplicate/combine/group), not for simple rename/expand operations.
- Decorative visuals (`shape`, `image`, `textbox`, `actionButton`, `basicShape`, `pageNavigator`, `bookmarkNavigator`) are excluded from visual rows by default; slicers remain. Enable **Include shape/image/buttons** (or `--include-decorative-visuals`) to include them.
- Screenshot pairing uses absolute position hints from `08_Visual_Summary`, then labels/sizes, then unique sizes. Slicers in hidden filter panels can be revealed by probing report bookmarks; this is recorded in `capture.json` (`revealed`) and missing items in `missingDetail`.
- Page/visual screenshots are cached under `outputs\TSD_assets\<report>_<id8>\`. Regeneration reuses a matching cache; refresh explicitly to recapture. Mobile screenshots are only produced for pages with a phone layout.
- Sidecar screenshot overrides always win; an empty string means “use captured screenshot”.

---

## 3. Model Analysis

**Model analysis** is read-only. Choose a source tab (**Service** or **Desktop**), then click **Analyze now** (or **Analysis**). It does not auto-run on selection and does not load old snapshots from disk.

- **Service**: select a workspace and semantic model from Power BI Service (XMLA Read required). Report usage is discovered through Fabric REST beta downstream relations.
- **Desktop**: select an open Power BI Desktop instance. The semantic model is read from the live local instance (`localhost:<port>`), so no sign-in is needed for model metadata. The report `.pbix` path is auto-detected from the PBIDesktop process; normally only the instance picker is shown. If the full path cannot be read (for example an unsaved/untitled file), the **Report (.pbix)** field and **Choose...** button appear as a fallback so you can choose the `.pbix` that is open in that Desktop window.
- Desktop matching checks: the `.pbix` must contain a local model and a readable report definition, its filename must match the open Desktop window, and at least one report field must exist in the active model. A thin/live-connection `.pbix` is rejected (use **Service**); a mismatched report is rejected with a clear message. Turn off **Include report usage** to analyze the model only. Report usage reads the saved `.pbix` from disk, so save in Power BI Desktop first to include unsaved report changes.

### Analysis options

- **Include report usage (pages, visuals, filters)** is enabled by default. Disabling it performs a fast model-only analysis: report usage is skipped, unreferenced fields become **Needs review** instead of **Unused**, and the Report results tab stays empty.
- **Include reports from other workspaces** (Service only) controls whether downstream reports outside the model workspace are scanned.
- **Stop** cancels a running analysis and saves partial results with incomplete coverage.

### Column sizes

Sizes come from VertiPaq DMV data:

- **Data**: `USED_SIZE` of `BASIC_DATA` segments.
- **Hierarchy**: `POS_TO_ID`/`ID_TO_POS` segments attributed to columns.
- **Dictionary**: `DICTIONARY_SIZE` per attribute.
- **Cardinality**: `Statistics_DistinctStates` when resident.
- **Size** = data + hierarchy + dictionary, matching DAX Studio/VertiPaq Analyzer totals rather than `.pbix` file size.
- Measures have no size and are excluded from size-saving totals.

Requires Premium/PPU/Fabric capacity with XMLA Read. Direct Lake models that are not resident may report `0 B` with a note.

### Usage and verdicts

Report usage is built from definitions, not field-name guessing:

1. Service: Fabric REST beta `relations/downstream` lists directly dependent reports for the dataset. Desktop: the single `.pbix` tied to the selected open Desktop instance is used (no Fabric discovery).
2. Report definitions are downloaded through Fabric `getDefinition` for Service, or extracted from the local `.pbix` for Desktop (PBIR and PBIR-Legacy supported; RDL/paginated skipped as `unsupported`).
3. Visual fields, report/page/visual filters, sort, conditional formatting, and visual calculations are scanned.
4. In-model usage is derived without extra requests: measure references, calculated objects, relationships, sort-by, hierarchies, RLS/OLS, calculation items, KPIs, calculated table columns, and M steps.

Verdicts:

| Status | Meaning |
|---|---|
| **Unused** | No references in reports, model, or M steps, with complete report coverage. |
| **Used** | Has references in reports or model. |
| **Must keep** | Used by relationship, sort-by, hierarchy, RLS/OLS, calculation item, KPI, calculated column/table, or M step. |
| **Needs review** | No references found yet, but coverage is incomplete (inaccessible report, unmapped field, scan limit, stopped, or discovery failed). |

Coverage is always shown. If report discovery fails or some reports cannot be scanned, fields without references become **Needs review**—never “safe to delete”.

Power BI App backing reports are excluded from usage analysis. App backing reports are recognized from Fabric App flags/prefix or by matching duplicate downstream names against the workspace member report list (same detection as the Lineage page); they appear in **Report results** with type **Apps** and are counted as `App skipped` in coverage, not as failed reports. Reports in other workspaces and My Workspace are not filtered separately; access failures are reported as `inaccessible` and lower coverage. Sources such as subscriptions, alerts, Excel/ad-hoc usage, Q&A, and end-user personalization are not detected.

### Tabs

Analysis results have ten tabs:

- **All results** — flat list of columns, measures, report-level measures, and explicit hierarchies with expandable usage groups.
- **Tables** — hierarchical table view with columns, measures, and usage groups.
- **Relationships** — relationship table plus table/card graph.
- **Roles** — model roles, members, and RLS/OLS table permissions.
- **Report results** — report/page/visual tree with used fields, filters, bookmarks, report-level measures, and custom visuals.
- **DAX expressions** — measures, calculated columns/tables, field parameter tables, and UDFs.
- **M queries** — table partitions, refresh policy expressions, shared M queries, parameters, and M functions.
- **Unloaded M queries** — shared M queries/parameters with their table consumers.
- **Health** — heuristic findings with severity filters and rule explanations.
- **Best practice** — curated reference-template BPA rules with violation scores and object lists.

Common interactions:

- Right-click rows or use `⋮` / `Shift+F10` for context actions (details, raw metadata, DAX/M expression, lineage, exports).
- **Column/Measure details** show properties, sizes, usage, dependencies, and raw JSON. Raw metadata is the DMV row as JSON, not data values.
- **Preview values** loads up to 100 sample rows/values on demand using the signed-in user's RLS context.
- **Column lineage graph** and **Outline** show model dependencies, M steps, report pages/visuals/filters, with graph zoom/pan/re-root and SVG/PNG export.
- **Exports** follow the active tab:
  - `Export Result` → `Result_<name>_<id8>.xlsx`
  - `Export tables` → `Table_Result_<name>_<id8>.xlsx`
  - `Export reports` → `Report_Result_<name>_<id8>.xlsx`
  - `Export relationships` → `Relationship_Result_<name>_<id8>.xlsx`
  - `Export DAX expressions` → `DAX_Expressions_<name>_<id8>.xlsx`
  - `Export M expressions` → `M_Expressions_<name>_<id8>.xlsx`
  - `Export unloaded power query` → `Unloaded_Power_Query_<name>_<id8>.xlsx`
  - `Export best practice` → `Best_Practice_<name>_<id8>.xlsx`
  - `Export health` → `Health_<name>_<id8>.xlsx`
  - `Export roles` → `Roles_<name>_<id8>.xlsx`
- Analysis results live only in server memory per dataset session (LRU 3). Restarting the server clears them; detail and export actions then ask you to analyze again.

### Roles, Health, and Best Practice

- **Roles** comes from `TMSCHEMA_ROLES`, `TMSCHEMA_ROLE_MEMBERSHIPS`, `TMSCHEMA_TABLE_PERMISSIONS`, and `TMSCHEMA_COLUMN_PERMISSIONS`. Export columns include role, member, table permission, full RLS expression, OLS flag, and counts (13 columns).
- **Health** uses heuristic checks in `core\model_health.py`: errors, unused/isolated tables, bidirectional/many-to-many/inactive/auto relationships, large dictionaries, unused calculated columns, page/report checks. Report practice score is shown only for scanned reports and is heuristic.
- **Best practice** uses the curated 22-rule catalog derived from the reference export template (the underlying full BPA catalog contains 71 rules with 54 evaluators and 17 not-evaluated rules). Scores use `round(severity × count × log10(N))` with `N` = columns + measures + tables + relationships (M queries excluded).

---

## 4. Table Sources

**Table sources** maps Power BI tables to M source tables/connectors for one or more semantic models without running model analysis first.

- Open the scope picker, choose workspaces, then choose models or enable **All semantic models in selected workspaces** (up to 100 models).
- Click **Build mapping** to run a background job.
- The result table has seven sortable columns: Workspace, Semantic model, Power BI table, Source table, Connector, Mode, Warnings.
- Search filters rows; connector legend summarizes connector counts.
- **Export table sources** writes `Table_Source_Mapping_<timestamp>.xlsx` inside `outputs\` only.
- Changing the selected scope marks the mapping for rebuild and disables export until rebuilt.

Source labels use the same M registry as workbook sheets `24_Table_Source_Mapping` and `02_Tables`; calculated tables and unresolved dynamic SQL are handled by the M parser.

---

## 5. Compare Model

**Compare model** compares two semantic models read-only.

- Each side can be **Service** (workspace + semantic model) or **Desktop** (open local instance); use **Swap** to reverse source/target.
- Comparison statuses: `Same definition`, `Different definition`, `Source only`, `Target only`.
- Suggested actions: `Skip`, `Create`, `Update`, `Delete` (target-only defaults to `Skip`).
- Default options follow ALM conventions: measures, relationships, expressions, and measure-dependency warnings enabled; roles, partitions, annotations, lineage tags, and raw TMSL off. Change them in **Options**.
- The result tree groups objects by Table → Measure/Relationship/Calculation item, plus root Data source/Expression/Role/Perspective/Culture.
- Selecting a row loads the exact TMDL/TMSL definitions and line diff lazily from the server. Large diffs show the first 400 lines with **Show full diff**; syntax highlighting is disabled above 800 lines.
- **Validate** is local validation only; **Generate script** writes a TOM definition manifest under `outputs\`; **Export CSV** exports all rows.
- There is no Apply button or write endpoint. Apply changes manually in Power BI Desktop/Service.

---

## 6. Partitions

**Partitions** is the only model write path in the web UI.

- Choose workspace and semantic model, then **Load inventory**. Inventory comes from TOM/XMLA and includes table, partition, row count, best-effort range, mode, source type, state, last processed, and modified time.
- Tables with more than one partition appear as expandable group rows (collapsed by default). Group rows summarize partition count, total rows, range, modes/sources/states, latest processed time, and an **Incremental** chip. **Expand all** / **Collapse all** are available; expansion state survives reloads while tables still exist.
- Row counts come from DMV `DISCOVER_STORAGE_TABLE_COLUMN_SEGMENTS` in a separate child process from TOM. If DMV is unavailable, rows show `-`.
- Ranges are best-effort from M literals (`RangeStart`/`RangeEnd`) and date patterns in partition names; missing values show `-`.
- **Process selected** sends one TMSL refresh command for the selected targets:
  - `full`, `automatic`, `dataOnly`, `clearValues`, `calculate`, `add`, `defragment`, `indexes`;
  - invalid combinations are rejected (`add` on calculated/DirectQuery; `defragment` applies at table level).
- Confirmation requires checking the acknowledgment and typing **PROCESS**. After TMSL is sent, it cannot be cancelled from the UI. **Stop** can cancel read operations (inventory, DMV row count, Compare snapshots) and terminates the child process; cached interactive login workers are retained so the MSOLAP session is not lost.
- Requires XMLA Read Write and write access to the workspace.

---

## 7. Lineage

**Lineage** shows workspace item lineage live without a database.

### Choosing an item

- Open the scope picker and choose **one workspace**, then **one root item**.
- Available item types: **Semantic model**, **Report**, **Paginated report**, **Dashboard**, **Dataflow**.
- Items come from Power BI Member REST (`datasets`, `reports`, `dashboards`, `dataflows`). The picker supports search and type filtering.

### Graph controls

- Direction: **Both**, **Upstream**, **Downstream**.
- Depth: 1–15 levels; maximum 300 graph nodes (excess nodes are reported as truncated).
- Node type filter, zoom −/+/Fit, canvas pan/drag, click node for details.
- **Set as root** or double-click a workspace item node to re-root the graph. Datasource nodes cannot be root.
- **Refresh lineage** forces a fresh fetch.
- Relationship data comes from Fabric REST beta `relations/upstream` and `relations/downstream`, cached in memory with a short TTL.

### App reports and datasources

- Reports backing a Power BI App remain visible, marked with an **APP** badge. Detail shows **Origin: Power BI App (backing report)**. CSV export includes an `is_app` column.
- **Datasource** nodes are added upstream of semantic models/dataflows from member REST `datasources` endpoints. Detail shows source type, server, database, path/URL, gateway. Shared datasources appear once.
- Datasource lookup is only performed for Both/Upstream directions and is subject to depth/node limits. If datasource lookup fails, the graph still renders and a warning is shown.
- Export **CSV**, **SVG**, or **PNG**. Files are written under `outputs\` and opened via the local server.

Separate from this page, the **Model analysis** page has column/measure lineage dialogs (Graph and Outline) built from the analysis result.

---

## 8. Backup and Restore

### Backup

- **Model** definitions come from Fabric `getDefinition` (TMDL + `definition.pbism`); no XMLA/TOM and no `model.bim`.
- **Report** parts are stored as returned (`getDefinition`, PBIR or PBIR-Legacy).
- One ZIP per item under `Backup_<workspace>_<time>\` plus `manifest.json`.
- Choose items with two multi-select combos (models and reports).
- **Backup format**:
  - `Separate ZIPs (restore-ready)` (default).
  - `PBIP projects (+ restore ZIPs)` keeps the restore ZIPs and also assembles `pbip/<slug>/` projects: thin (report only), thick (report + model), or model-only with a stub report. Report/model pairing uses `dataset_id`, then `definition.pbir` `semanticmodelid`, then name. Legacy report without a model for thin variant fails with a clear message.
- PBIP mode does not generate `.pbix`. Data, refresh schedules, permissions, credentials, and sensitivity labels are not included.

### Restore

- Choose a restore ZIP (separate definition ZIPs only; PBIP folders/ZIPs are not listed), target workspace, then validate.
- Without overwrite, creates `<name> restored <YYYY-MM-DD HHMM>`.
- With overwrite, replaces the whole target definition after confirmation.
- Uses Fabric `updateDefinition`/create with the signed-in account; no XMLA write permission required.
- Older ZIPs containing `model.bim` are still supported; TMDL is preferred when present.
- Restored models are not refreshed automatically; trigger refresh manually. Report dataset references are not automatically rebound.

---

## 9. Settings and Local Files

- **Microsoft 365 sign-in** is required for live workspace lists and Service actions.
- **Outputs** default to `outputs\` beside the app/repository; if the folder is read-only, `%LOCALAPPDATA%\BI Tools\outputs`.
- **Settings**: opens as a right-side drawer from the sidebar. Preferences live in `data\settings.json` (or fallback under `%LOCALAPPDATA%\BI Tools\data`). Legacy QSettings values are migrated once on first run.
- **Console dock** shows job logs (SSE), server session logs, and UI action/error logs. **Verbose** reveals debug lines; token/secret/RLS fields are redacted.
- Only one server instance runs at a time; launching again opens the existing server link.
- Local API access is protected by a one-time bootstrap token exchanged for an `HttpOnly`, `SameSite=Strict` cookie. `Host` and `Origin` are validated; there is no CORS.

See [`SECURITY_AND_COMPLIANCE.md`](SECURITY_AND_COMPLIANCE.md) for the full data-handling matrix.
