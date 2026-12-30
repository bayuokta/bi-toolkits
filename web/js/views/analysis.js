import { getSelectItem, getSelectValue, setSelectOptions, setSelectValue } from "../core/combo.js";
import { $, $$, escapeHtml } from "../core/dom.js";
import { fmtInt } from "../core/format.js";
import { highlightCode } from "../core/highlight.js";
import { icon } from "../core/icons.js";
import { state } from "../core/state.js";
import { api, apiReady } from "../core/api.js";
import { toast, setChip } from "../core/ui.js";
import { addLog, startJob, reportError } from "../core/jobs.js";
import { showView } from "../core/nav.js";
export {
  analysisIsOpen,
  analysisNote,
  analysisRowTarget,
  analysisSavePrefs,
  analysisSyncRelView,
  analysisSyncReportOptions,
} from "./analysis-shared.js";
export {
  analysisOpenBpRules,
  analysisOpenHealthRules,
} from "./analysis-rows.js";
export {
  analysisOpenMenu,
  analysisCloseMenu,
  analysisOpenSubmenu,
  analysisOpenSubmenu2,
  analysisCloseSubmenu,
  analysisCloseSubmenu2,
  copyTextValue,
} from "./analysis-menu.js";
export {
  analysisBeginRelNodeDrag,
  analysisMoveRelNode,
  analysisEndRelNodeDrag,
  applyAnalysisZoom,
  analysisSetZoom,
} from "./analysis-graph.js";
export {
  applyAnalysisCellTitles,
  analysisRender,
  analysisSetTab,
  analysisSetSort,
} from "./analysis-table.js";
export {
  analysisExportLineageImage,
  analysisLineageApplySearch,
  analysisLineageApplySelection,
  analysisLineageApplyView,
  analysisLineageApplyZoom,
  analysisLineageArtifactMarkup,
  analysisLineageAutoFit,
  analysisLineageCardText,
  analysisLineageClearHighlight,
  analysisLineageContext,
  analysisLineageContextHeads,
  analysisLineageDirectionButtons,
  analysisLineageEdgePath,
  analysisLineageEdgeRoutes,
  analysisLineageEdges,
  analysisLineageFetchGraph,
  analysisLineageFit,
  analysisLineageFocusSeed,
  analysisLineageGroupMarkup,
  analysisLineageHeadMembers,
  analysisLineageHeaderMarkup,
  analysisLineageIcon,
  analysisLineageLineageSet,
  analysisLineageMermaid,
  analysisLineageNodeMarkup,
  analysisLineageNotice,
  analysisLineageOpen,
  analysisLineageOutlineList,
  analysisLineageOutlineMarkup,
  analysisLineageOutlineSource,
  analysisLineageOutlineUsage,
  analysisLineagePngData,
  analysisLineageRender,
  analysisLineageRenderM,
  analysisLineageReroot,
  analysisLineageResizeCanvas,
  analysisLineageSelect,
  analysisLineageSelectMembers,
  analysisLineageShowEmpty,
  analysisLineageStatusClass,
  analysisLineageSubtitle,
  analysisLineageSvgClip,
  analysisLineageSvgDocument,
  analysisLineageSvgPalette,
  analysisLineageTargetMatches,
  analysisLineageTitle,
  analysisLineageTreeEdges,
  analysisLineageTreeMarkup,
  analysisLineageTreePath,
  analysisLineageViewButtons,
  analysisLineageZoomBy,
  analysisLoadLineage,
} from "./analysis-lineage-dialog.js";
import {
  DEPENDENCY_CATEGORY_GROUPS,
  DETAIL_GROUPS,
  MENU_ICONS,
  PROPERTY_HELP,
  UNSUPPORTED_LABELS,
  USAGE_FLAG_LABELS,
  analysisApplyPrefs,
  analysisApplyTabTools,
  analysisFindItem,
  analysisFindReport,
  analysisFmtBytes,
  analysisItemLabel,
  analysisNote,
  analysisPayload,
  analysisReportUrl,
  analysisSyncReportOptions,
  analysisTargetLabel,
  tStatus,
} from "./analysis-shared.js";
import {
  analysisMQueryForTable,
  analysisReportVisualName,
  analysisTreeGroups,
} from "./analysis-rows.js";
import {
  analysisCloseMenu,
  copyTextValue,
} from "./analysis-menu.js";
import {
  analysisApply,
  analysisLoadReportDetail,
  analysisRender,
  analysisSetTab,
} from "./analysis-table.js";
import {
  analysisExportLineageImage,
  analysisLineageMermaid,
  analysisLineageOpen,
} from "./analysis-lineage-dialog.js";
export {
  analysisCopyMermaid,
  analysisExport,
  analysisExportDependencies,
  analysisExportLineage,
  analysisExportObject,
  analysisExportUses,
} from "./analysis-export.js";
import {
  analysisCopyMermaid,
  analysisExportDependencies,
  analysisExportLineage,
  analysisExportObject,
  analysisExportUses,
} from "./analysis-export.js";
export {
  analysisCopyItemJson,
  analysisCopyMdxColumns,
  analysisCopyModelName,
  analysisDependencySub,
  analysisDependencyText,
  analysisDetailRow,
  analysisDetailsMarkup,
  analysisExpressionMarkup,
  analysisFetchRawMetadata,
  analysisFindRelationship,
  analysisFindReportBookmark,
  analysisFindReportVisual,
  analysisHealthOpen,
  analysisItemDependenciesMarkup,
  analysisItemPropertiesMarkup,
  analysisItemTabs,
  analysisItemUsageMarkup,
  analysisLoadItemRaw,
  analysisOpenBookmarkDetails,
  analysisOpenBrokenVisuals,
  analysisOpenDetails,
  analysisOpenInfoDialog,
  analysisOpenItemDetails,
  analysisOpenMdxOptions,
  analysisOpenModelDetails,
  analysisOpenModelTmsl,
  analysisOpenPlotVisuals,
  analysisOpenPreview,
  analysisOpenRawMetadata,
  analysisOpenRelationshipDetails,
  analysisOpenReportInfo,
  analysisOpenTableArtifacts,
  analysisOpenTableDetails,
  analysisOpenTableMExpression,
  analysisOpenUnloadedDetails,
  analysisOpenUnloadedMExpression,
  analysisOpenVisualDetails,
  analysisOpenVisualFilters,
  analysisOpenVisualLineage,
  analysisPrettyJson,
  analysisRelationshipCardinality,
  analysisReloadRawMetadata,
  analysisRenderItemDetails,
  analysisRenderPreview,
  analysisReportDefinition,
  analysisResetPreview,
  analysisResetRawMetadata,
  analysisRunPreview,
  analysisShowTable,
  analysisUnloadedItem,
} from "./analysis-details.js";
import {
  analysisCopyMdxColumns,
  analysisCopyModelName,
  analysisFindRelationship,
  analysisFindReportVisual,
  analysisOpenBookmarkDetails,
  analysisOpenBrokenVisuals,
  analysisOpenDetails,
  analysisOpenItemDetails,
  analysisOpenMdxOptions,
  analysisOpenModelDetails,
  analysisOpenModelTmsl,
  analysisOpenPlotVisuals,
  analysisOpenPreview,
  analysisOpenRawMetadata,
  analysisOpenRelationshipDetails,
  analysisOpenReportInfo,
  analysisOpenTableArtifacts,
  analysisOpenTableDetails,
  analysisOpenTableMExpression,
  analysisOpenUnloadedDetails,
  analysisOpenUnloadedMExpression,
  analysisOpenVisualDetails,
  analysisOpenVisualFilters,
  analysisOpenVisualLineage,
  analysisReportDefinition,
  analysisShowTable,
} from "./analysis-details.js";

  export function analysisLoad() {
    if (!apiReady()) return Promise.resolve("The local API is not ready.");
    var previousWorkspace = getSelectValue("wsSelect");
    return api().get("/api/analysis/state").then(function (data) {
      var options = (data.workspaces || []).map(function (item) {
        return { value: item.id, label: item.label, data: item };
      });
      setSelectOptions("wsSelect", options, "Choose a workspace.");
      var nextWorkspace = getSelectValue("wsSelect");
      if (!nextWorkspace || nextWorkspace !== previousWorkspace) {
        setSelectOptions("modelSelect", [], "Choose a semantic model.");
      }
      analysisApplyPrefs(data.settings || {});
      analysisApplySourceUI();
      var missing = data.credentials_missing || [];
      setChip(
        $("#spStatus"),
        missing.length ? "warn" : "ok",
        missing.length
          ? "Not signed in"
          : "Signed in"
      );
      analysisApplyTabTools(state.analysisTab, false);
      analysisRender();
      if (!(data.workspaces || []).length) {
        return data.hint || "No workspaces available. Sign in from Settings.";
      }
      return data;
    }).catch(function (error) {
      addLog("Workspaces could not be loaded: " + error.message, "warn");
      return error.message || "Workspaces could not be loaded.";
    });
  }

  function analysisApplySourceUI() {
    var desktop = state.analysisSource === "desktop";
    var serviceButton = $("#analysisSrcService");
    var desktopButton = $("#analysisSrcDesktop");
    if (serviceButton) {
      serviceButton.setAttribute("aria-pressed", String(!desktop));
    }
    if (desktopButton) {
      desktopButton.setAttribute("aria-pressed", String(desktop));
    }
    var servicePane = $("#analysisPaneService");
    var desktopPane = $("#analysisPaneDesktop");
    if (servicePane) servicePane.hidden = desktop;
    if (desktopPane) desktopPane.hidden = !desktop;
    var hint = $("#analysisSourceHint");
    if (hint) {
      hint.textContent = desktop
        ? "Reads the open Power BI Desktop model and its saved .pbix report."
        : "Reads a published semantic model from Power BI Service.";
    }
    analysisSyncReportOptions();
  }

  export function analysisSetSource(source) {
    var next = source === "desktop" ? "desktop" : "service";
    if (next === state.analysisSource) {
      analysisApplySourceUI();
      return;
    }
    state.analysisSource = next;
    state.analysis = null;
    state.analysisNote = "";
    state.analysisTarget = null;
    analysisApplySourceUI();
    analysisRender();
  }

  export function analysisLoadInstances() {
    if (!apiReady()) return Promise.resolve("The local API is not ready.");
    return api().get("/api/analysis/desktop-instances").then(function (data) {
      var items = data.instances || [];
      state.analysisDesktopInstances = items;
      var options = items.map(function (item) {
        return {
          value: String(item.port) + "|" + item.catalog,
          label: item.label,
          data: item
        };
      });
      setSelectOptions("analysisDesktopInstance", options, "Choose an open Desktop instance.");
      if (!getSelectValue("analysisDesktopInstance") && items.length === 1) {
        setSelectValue(
          "analysisDesktopInstance",
          String(items[0].port) + "|" + items[0].catalog
        );
      }
      var hint = $("#analysisInstanceHint");
      if (hint) {
        hint.textContent = data.hint || "Choose an open Power BI Desktop instance.";
      }
      analysisDesktopInstanceChanged();
      if (!items.length) {
        return data.hint || "No Power BI Desktop instance is open.";
      }
      return data;
    }).catch(function (error) {
      addLog("The Power BI Desktop instance list could not be loaded: " + error.message, "warn");
      return error.message || "The Power BI Desktop instance list could not be loaded.";
    });
  }

  export function analysisDesktopInstanceChanged() {
    var selected = getSelectItem("analysisDesktopInstance");
    var item = selected && selected.data ? selected.data : null;
    var previous = state.analysisDesktopInstance;
    var changed = !previous || !item ||
      Number(previous.port) !== Number(item.port) ||
      String(previous.catalog || "") !== String(item.catalog || "");
    state.analysisDesktopInstance = item;
    if (changed) {
      state.analysis = null;
      state.analysisNote = "";
      state.analysisTarget = null;
    }
    if (item && item.file_path) {
      state.analysisReportPath = item.file_path;
      state.analysisReportAuto = true;
    } else if (changed) {
      state.analysisReportPath = "";
      state.analysisReportAuto = false;
    }
    var input = $("#analysisReportPath");
    if (input) input.value = state.analysisReportPath || "";
    analysisSyncReportOptions();
    if (changed) analysisRender();
  }

  export function analysisSetReportPath(path) {
    var next = String(path || "").trim();
    if (!next) return;
    if (next !== state.analysisReportPath) {
      state.analysis = null;
      state.analysisNote = "";
      state.analysisTarget = null;
    }
    state.analysisReportPath = next;
    state.analysisReportAuto = false;
    var input = $("#analysisReportPath");
    if (input) input.value = next;
    analysisSyncReportOptions();
    analysisRender();
  }

  export function analysisLoadDatasets(keep) {
    var workspaceId = getSelectValue("wsSelect");
    var previousModel = getSelectValue("modelSelect");
    if (!keep) {
      state.analysis = null;
      state.analysisNote = "";
      state.analysisTarget = null;
    }
    if (!workspaceId || !apiReady()) {
      setSelectOptions("modelSelect", [], "Choose a semantic model.");
      if (!keep) analysisRender();
      return Promise.resolve("Choose a workspace first.");
    }
    if (!keep) {
      setSelectOptions("modelSelect", [], "Loading datasets.");
      $("#analyzeSummary").textContent = "Loading semantic models.";
    }
    return api().get(
      "/api/analysis/workspaces/" + encodeURIComponent(workspaceId) + "/datasets"
    ).then(function (data) {
      var datasets = data.datasets || [];
      setSelectOptions("modelSelect", datasets.map(function (item) {
        return { value: item.id, label: item.name, data: item };
      }), "Choose a semantic model.");
      if (keep && previousModel) {
        var exists = datasets.some(function (item) {
          return String(item.id) === String(previousModel);
        });
        if (exists) setSelectValue("modelSelect", previousModel);
      }
      $("#analyzeSummary").textContent = "Choose a semantic model to analyze.";
      if (!keep) analysisRender();
      if (!datasets.length) {
        return "This workspace has no readable semantic models.";
      }
      return data;
    }).catch(function (error) {
      if (!keep) setSelectOptions("modelSelect", [], "Choose a semantic model.");
      $("#analyzeSummary").textContent = (error.message);
      reportError(error);
      return error.message || "Semantic models could not be loaded.";
    });
  }

  function analysisSetSubtree(target, open) {
    var item = analysisFindItem(target.kind, target.table, target.name, target.report || "");
    if (!item) return;
    var id = "item:" + target.kind + ":" + item.table + ":" + item.name +
      (target.kind === "report-measure" ? ":" + (target.report || "") : "");
    state.analysisForceOpen = null;
    state.analysisOpen[id] = open;
    (item.children || []).forEach(function (_group, index) {
      state.analysisOpen[id + ":g" + index] = open;
    });
    analysisRender();
  }

  function analysisSetReportRowOpen(target, open) {
    var id = String(target.id || "");
    if (!id) return;
    state.analysisForceOpen = null;
    state.analysisOpen[id] = open;
    Object.keys(state.analysisOpen).forEach(function (key) {
      if (key.indexOf(id + ":") === 0) state.analysisOpen[key] = open;
    });
    analysisCloseMenu(false);
    analysisRender();
  }

  function analysisSetTableSubtree(table, open) {
    var group = analysisTreeGroups().filter(function (item) {
      return item.name === table;
    })[0];
    if (!group) return;
    var id = "tbl:" + table;
    state.analysisForceOpen = null;
    state.analysisOpen[id] = open;
    (group.children || []).forEach(function (_child, index) {
      state.analysisOpen[id + ":g" + index] = open;
    });
    analysisRender();
  }

  export function analysisRunMenuAction(action) {
    var target = state.analysisMenuTarget;
    if (!target) return;
    if (action === "unloaded-details") {
      analysisCloseMenu(false);
      analysisOpenUnloadedDetails(target.name);
      return;
    }
    if (action === "unloaded-m-expression") {
      analysisCloseMenu(false);
      analysisOpenUnloadedMExpression(target.name);
      return;
    }
    if (target.kind === "unloaded") {
      if (action === "expand" || action === "collapse") {
        state.analysisOpen["unloaded:" + target.name] = action === "expand";
        analysisCloseMenu(false);
        analysisRender();
        return;
      }
      if (action === "copy") {
        copyTextValue(target.name);
        analysisCloseMenu(true);
        return;
      }
      if (action === "model-details") {
        analysisCloseMenu(false);
        analysisOpenModelTmsl();
        return;
      }
      analysisCloseMenu(true);
      return;
    }
    var item = analysisFindItem(target.kind, target.table, target.name, target.report || "");
    var reportKinds = ["report", "page", "bookmark", "visual"];
    if (!item && target.kind !== "table" && target.kind !== "relationship" &&
        target.kind !== "mtable" && target.kind !== "mexpression" &&
        reportKinds.indexOf(target.kind) === -1) {
      analysisCloseMenu(false);
      return;
    }
    if (action === "expand" || action === "collapse") {
      if (target.kind === "table") {
        analysisSetTableSubtree(target.table, action === "expand");
        return;
      }
      if (target.kind === "mtable") {
        state.analysisOpen[target.name] = action === "expand";
        analysisCloseMenu(false);
        analysisRender();
        return;
      }
      if (target.kind === "mexpression") {
        state.analysisOpen[target.table] = action === "expand";
        analysisCloseMenu(false);
        analysisRender();
        return;
      }
      if (reportKinds.indexOf(target.kind) !== -1) {
        analysisSetReportRowOpen(target, action === "expand");
        return;
      }
      analysisSetSubtree(target, action === "expand");
      return;
    }
    if (action === "copy") {
      if (target.kind === "relationship") {
        var relationship = analysisFindRelationship(target.name);
        copyTextValue(
          relationship
            ? (relationship.label || relationship.full_name ||
              relationship.relationship_id || target.name)
            : target.name
        );
      } else if (target.kind === "mtable") {
        copyTextValue(target.table);
      } else if (target.kind === "mexpression") {
        copyTextValue(target.name);
      } else if (reportKinds.indexOf(target.kind) !== -1) {
        var visibleName = target.name;
        if (target.kind === "report") {
          var copiedReport = analysisFindReport(target.name) || {};
          visibleName = copiedReport.report_name || target.name;
        }
        if (target.kind === "visual") {
          var copiedVisual = analysisFindReportVisual(
            target.table, target.page, target.name
          );
          if (copiedVisual) {
            visibleName = analysisReportVisualName(copiedVisual.visual);
          }
        }
        copyTextValue(visibleName);
      } else {
        copyTextValue(
          target.kind === "table"
            ? target.table
            : analysisItemLabel(item, target.kind)
        );
      }
      analysisCloseMenu(true);
      return;
    }
    if (action === "relationship-details") {
      analysisCloseMenu(false);
      analysisOpenRelationshipDetails(target);
      return;
    }
    if (action === "report-info") {
      analysisCloseMenu(false);
      analysisOpenReportInfo(target);
      return;
    }
    if (action === "report-definition") {
      analysisCloseMenu(false);
      analysisReportDefinition(target, "report", "Report definition");
      return;
    }
    if (action === "plot-visuals") {
      analysisCloseMenu(false);
      analysisOpenPlotVisuals(target);
      return;
    }
    if (action === "broken-visuals") {
      analysisCloseMenu(false);
      analysisOpenBrokenVisuals(target);
      return;
    }
    if (action === "open-service") {
      analysisCloseMenu(false);
      var linkedReport = analysisFindReport(target.name) || {};
      var serviceUrl = analysisReportUrl(
        linkedReport.workspace_id, linkedReport.report_id || target.name
      );
      if (serviceUrl && linkedReport.report_source !== "File") {
        window.open(serviceUrl, "_blank", "noopener");
      }
      return;
    }
    if (action === "page-definition") {
      analysisCloseMenu(false);
      analysisReportDefinition(target, "page", "Page definition");
      return;
    }
    if (action === "bookmark-details") {
      analysisCloseMenu(false);
      analysisOpenBookmarkDetails(target);
      return;
    }
    if (action === "visual-details") {
      analysisCloseMenu(false);
      analysisOpenVisualDetails(target);
      return;
    }
    if (action === "visual-definition") {
      analysisCloseMenu(false);
      analysisReportDefinition(target, "visual", "Visual definition");
      return;
    }
    if (action === "visual-lineage-graph") {
      analysisCloseMenu(false);
      analysisOpenVisualLineage(target);
      return;
    }
    if (action === "visual-filters") {
      analysisCloseMenu(false);
      analysisOpenVisualFilters(target);
      return;
    }
    if (action === "details") {
      analysisCloseMenu(false);
      analysisOpenItemDetails(target);
      return;
    }
    if (action === "dax") {
      analysisCloseMenu(false);
      analysisOpenDetails(target, "dax");
      return;
    }
    if (action.indexOf("item-dependencies:") === 0) {
      var depCategory = action.slice("item-dependencies:".length);
      analysisCloseMenu(false);
      analysisOpenItemDetails(target, "dependencies", depCategory);
      return;
    }
    if (action.indexOf("export-object:") === 0) {
      analysisCloseMenu(false);
      analysisExportObject(target, action.slice("export-object:".length));
      return;
    }
    if (action === "export-uses-xlsx") {
      analysisCloseMenu(false);
      analysisExportUses(target);
      return;
    }
    if (action.indexOf("table-export-object:") === 0) {
      analysisCloseMenu(false);
      analysisExportObject(
        { kind: "table", table: target.table, name: target.table },
        action.slice("table-export-object:".length)
      );
      return;
    }
    if (action === "table-export-uses-xlsx") {
      analysisCloseMenu(false);
      analysisExportUses({ kind: "table", table: target.table, name: target.table });
      return;
    }
    if (action === "view-m-expression") {
      analysisCloseMenu(false);
      analysisOpenTableMExpression(target);
      return;
    }
    if (action === "view-artifacts") {
      analysisCloseMenu(false);
      analysisOpenTableArtifacts(target);
      return;
    }
    if (action === "table-raw-metadata") {
      analysisCloseMenu(false);
      analysisOpenRawMetadata({
        kind: "table",
        table: target.table,
        name: target.table
      });
      return;
    }
    if (action === "mdx-options:enabled") {
      analysisCloseMenu(false);
      analysisOpenMdxOptions(
        target, "true", "isAvailableInMdx enabled table"
      );
      return;
    }
    if (action === "mdx-options:copy") {
      analysisCloseMenu(false);
      analysisCopyMdxColumns(target);
      return;
    }
    if (action.indexOf("mdx-options:") === 0) {
      analysisCloseMenu(false);
      analysisOpenMdxOptions(target, action.slice("mdx-options:".length));
      return;
    }
    if (action === "model-details") {
      analysisCloseMenu(false);
      analysisOpenModelTmsl();
      return;
    }
    if (action === "lineage" || action === "lineage-graph" ||
        action.indexOf("lineage-graph:") === 0) {
      var category = "all";
      var view = action === "lineage" ? "outline" : "graph";
      if (action.indexOf("lineage-graph:") === 0) {
        category = action.slice("lineage-graph:".length);
      }
      analysisCloseMenu(false);
      analysisLineageOpen(target, view, category);
      return;
    }
    if (action === "raw-metadata") {
      analysisCloseMenu(false);
      analysisOpenRawMetadata(target);
      return;
    }
    if (action === "preview") {
      analysisCloseMenu(false);
      analysisOpenPreview(target);
      return;
    }
    if (action === "table-details" || action === "table-show" ||
        action === "table-copy" || action === "table-lineage") {
      analysisCloseMenu(action === "table-copy");
      if (action === "table-details") analysisOpenTableDetails(target);
      else if (action === "table-show") analysisShowTable(target);
      else if (action === "table-copy") copyTextValue(target.table);
      else {
        analysisLineageOpen(
          { kind: "table", table: target.table, name: target.table },
          "graph",
          "all"
        );
      }
      return;
    }
    if (action === "model-details" || action === "model-copy" ||
        action === "model-rerun" || action === "model-settings") {
      analysisCloseMenu(false);
      if (action === "model-details") analysisOpenModelDetails();
      else if (action === "model-copy") analysisCopyModelName();
      else if (action === "model-rerun") analysisRun();
      else showView("pengaturan");
      return;
    }
    if (action === "export-lineage-svg" || action === "export-lineage-png") {
      analysisCloseMenu(false);
      analysisExportLineageImage(
        target,
        action === "export-lineage-png" ? "png" : "svg"
      );
      return;
    }
    if (action === "export-lineage-csv" || action === "export-lineage-json") {
      analysisCloseMenu(false);
      analysisExportLineage(target, action === "export-lineage-json" ? "json" : "csv");
      return;
    }
    if (action === "copy-lineage-mermaid") {
      analysisCloseMenu(false);
      analysisCopyMermaid(target);
      return;
    }
    if (action === "export-dependencies-csv") {
      analysisCloseMenu(false);
      analysisExportDependencies(target);
      return;
    }
    analysisCloseMenu(true);
  }




















































  export function analysisRun() {
    if (!apiReady()) return;
    var desktop = state.analysisSource === "desktop";
    var target;
    if (desktop) {
      var instance = state.analysisDesktopInstance;
      if (!instance) {
        toast("Choose a Power BI Desktop instance first");
        return;
      }
      if ($("#includeReports").checked && !state.analysisReportPath) {
        toast("Choose the report .pbix or turn off Include report usage");
        return;
      }
      target = "desktop:" + instance.port + ":" + instance.catalog;
    } else {
      if (!getSelectValue("wsSelect") || !getSelectValue("modelSelect")) {
        toast("Choose a workspace and semantic model first");
        return;
      }
      target = getSelectValue("modelSelect");
    }
    state.analysisRunning = true;
    state.analysisTarget = target;
    $("#stopAnalyze").hidden = false;
    $("#analyzeSummary").textContent = "Analyzing the semantic model…";
    startJob({
      kind: "analysis",
      path: "/api/analysis/run",
      body: analysisPayload(),
      label: "Semantic Model Analysis",
      button: $("#runAnalyze"),
      onDone: function (snapshot) {
        state.analysisRunning = false;
        $("#stopAnalyze").hidden = true;
        var same;
        if (desktop) {
          var current = state.analysisDesktopInstance;
          same = state.analysisSource === "desktop" && Boolean(current) &&
            target === "desktop:" + current.port + ":" + current.catalog;
        } else {
          same = state.analysisSource === "service" &&
            target === getSelectValue("modelSelect");
        }
        state.analysisTarget = null;
        if (!same) {
          toast("Analysis finished for a previous model and was not applied.");
          analysisRender();
          return;
        }
        if (snapshot.result) {
          analysisApply(snapshot.result, analysisNote(snapshot.result));
        }
      },
      onError: function () {
        state.analysisRunning = false;
        $("#stopAnalyze").hidden = true;
        state.analysisTarget = null;
        analysisRender();
      }
    });
  }

  export function analysisStop() {
    if (!state.jobId || !apiReady()) return;
    api().post("/api/jobs/" + encodeURIComponent(state.jobId) + "/cancel", {})
      .then(function () { toast("Stop request sent"); })
      .catch(reportError);
  }