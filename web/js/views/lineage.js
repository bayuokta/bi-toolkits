// Halaman Lineage: pilih satu workspace + satu item, tampilkan graph live
// dari Fabric relations (upstream/downstream/both) tanpa database.

import { $, $$, escapeHtml } from "../core/dom.js";
import { fmtInt } from "../core/format.js";
import { getSelectValue, setSelectOptions } from "../core/combo.js";
import { api, apiReady } from "../core/api.js";
import { reportError } from "../core/jobs.js";
import { state } from "../core/state.js";
import { toast } from "../core/ui.js";

var MAX_DEPTH = 15;
var LINEAGE_NODE_W = 176;
var LINEAGE_NODE_H = 64;
var LINEAGE_COL_GAP = 44;
var LINEAGE_ROW_GAP = 20;

var NODE_HUE_BY_TYPE = {
  database: "db",
  datasource: "db",
  dataflow: "flow",
  "data-flow": "flow",
  "dataflow-gen2": "flow",
  "data-flow-gen2": "flow",
  "semantic model": "model",
  semanticmodel: "model",
  dataset: "model",
  table: "table",
  tables: "table",
  measure: "measure",
  report: "report",
  paginatedreport: "report",
  app: "report",
  dashboard: "neutral",
  workspace: "neutral"
};

var NODE_ICON_IDS = {
  db: "#i-database",
  flow: "#i-workflow",
  model: "#i-box",
  table: "#i-table",
  measure: "#i-sigma",
  report: "#i-file-text",
  neutral: "#i-info"
};

var NODE_TYPE_LABELS = {
  semanticmodel: "Semantic model",
  dataset: "Semantic model",
  report: "Report",
  paginatedreport: "Paginated report",
  dashboard: "Dashboard",
  dataflow: "Dataflow",
  "dataflow-gen2": "Dataflow Gen2",
  datasource: "Datasource"
};

var PICKER_TYPE_BY_NODE = {
  semanticmodel: "semantic_model",
  dataset: "semantic_model",
  report: "report",
  paginatedreport: "paginated_report",
  dashboard: "dashboard",
  dataflow: "dataflow",
  "dataflow-gen2": "dataflow"
};

var view = {
  bound: false,
  loaded: false,
  loading: false,
  statePromise: null,
  workspaces: [],
  hint: "",
  itemTypes: [],
  itemTypeLabels: {},
  pickWorkspaceId: "",
  pickItemId: "",
  wsQuery: "",
  itemQuery: "",
  itemTypeFilter: "",
  itemsByWorkspace: {},
  itemLoading: {},
  itemErrors: {},
  target: null,
  requestSeq: 0
};

function setSvgVisible(svg, visible) {
  if (!svg) return;
  if (visible) svg.removeAttribute("hidden");
  else svg.setAttribute("hidden", "");
}

function nodeHue(type) {
  return NODE_HUE_BY_TYPE[String(type || "").toLowerCase()] || "neutral";
}

function nodeTypeLabel(type) {
  var key = String(type || "").toLowerCase();
  if (NODE_TYPE_LABELS[key]) return NODE_TYPE_LABELS[key];
  return String(type || "")
    .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    .toUpperCase();
}

function nodeTypeName(type) {
  var key = String(type || "").toLowerCase();
  if (NODE_TYPE_LABELS[key]) return NODE_TYPE_LABELS[key];
  return String(type || "").replace(/([a-z0-9])([A-Z])/g, "$1 $2");
}

function nodeIconMarkup(hue, x, y) {
  return '<g class="node-icon" transform="translate(' + x + " " + y + ')" fill="none" ' +
    'stroke="currentColor" stroke-width="2.6" stroke-linecap="round" ' +
    'stroke-linejoin="round" aria-hidden="true">' +
    '<use href="' + (NODE_ICON_IDS[hue] || NODE_ICON_IDS.neutral) +
    '" width="10" height="10"></use></g>';
}

function nodeIsApp(node) {
  return Boolean(node && (
    Boolean(node.is_app) ||
    Boolean(node.payload && node.payload.is_app)
  ));
}

function appBadgeMarkup(pos, nodeW, nodeH) {
  var x = pos.x + nodeW - 31;
  var y = pos.y + 4;
  return '<g class="lineage-app-badge">' +
    '<rect x="' + x + '" y="' + y + '" width="27" height="10" rx="5"></rect>' +
    '<text class="lineage-app-text" x="' + (x + 13.5) + '" y="' +
    (y + 7.2) + '">APP</text></g>';
}

function clipLabel(text, max) {
  var value = String(text || "");
  return value.length > max ? value.slice(0, max - 1) + "\u2026" : value;
}

function typeLabel(type) {
  var key = String(type || "");
  if (NODE_TYPE_LABELS[key.toLowerCase()]) return NODE_TYPE_LABELS[key.toLowerCase()];
  return nodeTypeName(key);
}

function workspaceById(id) {
  for (var i = 0; i < view.workspaces.length; i += 1) {
    if (view.workspaces[i].id === id) return view.workspaces[i];
  }
  return null;
}

function workspaceLabel(item) {
  return item ? (item.label || item.name || item.id) : "";
}

function selectedItem() {
  var items = view.itemsByWorkspace[view.pickWorkspaceId] || [];
  for (var i = 0; i < items.length; i += 1) {
    if (items[i].id === view.pickItemId) return items[i];
  }
  return null;
}

function matches(text, query) {
  return !query || String(text || "").toLowerCase().indexOf(query) >= 0;
}

function typeOptionsHtml() {
  var html = '<option value="">All types</option>';
  view.itemTypes.forEach(function (item) {
    html += '<option value="' + escapeHtml(item.value) + '">' +
      escapeHtml(item.label) + "</option>";
  });
  return html;
}

// --------------------------------------------------------------- state/picker
function loadState() {
  if (!apiReady()) return Promise.resolve(null);
  if (view.statePromise) return view.statePromise;
  view.loading = true;
  view.statePromise = api().get("/api/lineage/state").then(function (data) {
    view.loading = false;
    view.loaded = true;
    view.workspaces = data.workspaces || [];
    view.hint = data.hint || "";
    view.itemTypes = data.item_types || [];
    view.itemTypeLabels = {};
    view.itemTypes.forEach(function (item) {
      view.itemTypeLabels[item.value] = item.label;
    });
    if (data.depth) state.depth = Math.max(1, Math.min(MAX_DEPTH, Number(data.depth)));
    if (["both", "upstream", "downstream"].indexOf(data.direction) >= 0) {
      state.direction = data.direction;
    }
    var filter = $("#lineageItemTypeFilter");
    if (filter) {
      filter.innerHTML = typeOptionsHtml();
      filter.value = view.itemTypeFilter;
    }
    renderAll();
    if (view.pickWorkspaceId) ensureWorkspaceItems(view.pickWorkspaceId);
    return data;
  }).catch(function (error) {
    view.loading = false;
    view.statePromise = null;
    renderAll();
    reportError(error);
    return null;
  }).finally(function () {
    view.statePromise = null;
  });
  return view.statePromise;
}

function ensureWorkspaceItems(workspaceId, refresh) {
  if (!workspaceId || !apiReady()) return;
  if (!refresh && view.itemsByWorkspace[workspaceId]) return;
  if (view.itemLoading[workspaceId]) return;
  view.itemLoading[workspaceId] = true;
  delete view.itemErrors[workspaceId];
  renderPicker();
  api().get(
    "/api/lineage/workspaces/" + encodeURIComponent(workspaceId) + "/items"
  ).then(function (data) {
    view.itemLoading[workspaceId] = false;
    view.itemsByWorkspace[workspaceId] = data.items || [];
    renderPicker();
  }).catch(function (error) {
    view.itemLoading[workspaceId] = false;
    view.itemErrors[workspaceId] = error && error.message ? error.message : String(error);
    renderPicker();
    reportError(error);
  });
}

function renderWorkspaceList() {
  var box = $("#lineageWsList");
  if (!box) return;
  if (view.loading && !view.workspaces.length) {
    box.innerHTML = '<div class="src-picker-empty">Loading workspaces...</div>';
    return;
  }
  var query = String(view.wsQuery || "").trim().toLowerCase();
  var items = view.workspaces.filter(function (item) {
    return matches(item.label || item.name, query) || matches(item.name, query);
  });
  if (!items.length) {
    box.innerHTML = '<div class="src-picker-empty">' +
      (view.workspaces.length ? "No workspaces match." :
        escapeHtml(view.hint || "No workspaces available.")) + "</div>";
    return;
  }
  box.innerHTML = items.map(function (item) {
    var checked = item.id === view.pickWorkspaceId;
    return '<label class="src-check' + (checked ? " is-checked" : "") + '">' +
      '<input type="radio" name="lineageWsPick" data-lineage-ws="' +
      escapeHtml(item.id) + '"' + (checked ? " checked" : "") + ">" +
      '<span class="src-check-box" aria-hidden="true"><svg class="od-icon" ' +
      'viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" ' +
      'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<use href="#i-check"></use></svg></span>' +
      '<span class="src-check-copy"><span class="src-check-name">' +
      escapeHtml(workspaceLabel(item)) + "</span></span></label>";
  }).join("");
}

function renderItemList() {
  var box = $("#lineageItemList");
  if (!box) return;
  var workspaceId = view.pickWorkspaceId;
  if (!workspaceId) {
    box.innerHTML = '<div class="src-picker-empty">' +
      "Choose a workspace to list items.</div>";
    return;
  }
  if (view.itemLoading[workspaceId]) {
    box.innerHTML = '<div class="src-picker-empty">Loading items...</div>';
    return;
  }
  if (view.itemErrors[workspaceId]) {
    box.innerHTML = '<div class="src-picker-empty">' +
      escapeHtml(view.itemErrors[workspaceId]) + "</div>";
    return;
  }
  var items = view.itemsByWorkspace[workspaceId];
  if (!items) {
    box.innerHTML = '<div class="src-picker-empty">Loading items...</div>';
    return;
  }
  var query = String(view.itemQuery || "").trim().toLowerCase();
  var type = view.itemTypeFilter || "";
  var visible = items.filter(function (item) {
    if (type && item.type !== type) return false;
    return matches(item.name, query) || matches(item.type_label, query);
  });
  if (!visible.length) {
    box.innerHTML = '<div class="src-picker-empty">' +
      (items.length ? "No items match." : "No items in this workspace.") +
      "</div>";
    return;
  }
  box.innerHTML = visible.map(function (item) {
    var checked = item.id === view.pickItemId;
    return '<label class="src-check' + (checked ? " is-checked" : "") + '">' +
      '<input type="radio" name="lineageItemPick" data-lineage-item="' +
      escapeHtml(item.id) + '"' + (checked ? " checked" : "") + ">" +
      '<span class="src-check-box" aria-hidden="true"><svg class="od-icon" ' +
      'viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" ' +
      'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<use href="#i-check"></use></svg></span>' +
      '<span class="src-check-copy"><span class="src-check-name">' +
      escapeHtml(item.name) + '</span><span class="src-check-sub">' +
      escapeHtml(item.type_label || item.type) + "</span></span></label>";
  }).join("");
}

function updatePickerState() {
  var workspace = workspaceById(view.pickWorkspaceId);
  var item = selectedItem();
  var wsCount = $("#lineageWsCount");
  if (wsCount) {
    wsCount.textContent = view.loading && !view.workspaces.length
      ? "Loading..."
      : (workspace ? "1 selected" : "0 selected");
  }
  var itemCount = $("#lineageItemCount");
  if (itemCount) {
    var total = (view.itemsByWorkspace[view.pickWorkspaceId] || []).length;
    if (view.itemLoading[view.pickWorkspaceId]) itemCount.textContent = "Loading...";
    else if (view.pickWorkspaceId && view.itemsByWorkspace[view.pickWorkspaceId]) {
      itemCount.textContent = item ? "1 selected" : fmtInt(total) + " available";
    } else {
      itemCount.textContent = "0 selected";
    }
  }
  var summary = $("#lineagePickerSummary");
  if (summary) {
    if (workspace && item) {
      summary.textContent = workspaceLabel(workspace) + " \u00b7 " + item.name;
    } else if (workspace) {
      summary.textContent = workspaceLabel(workspace) + " \u00b7 no item selected";
    } else {
      summary.textContent = "No selection";
    }
  }
  var note = $("#lineagePickerNote");
  if (note) {
    note.textContent = view.itemErrors[view.pickWorkspaceId] ||
      "Choose one workspace and one item to trace its lineage. All five item types are listed.";
  }
  var apply = $("#lineagePickerApply");
  if (apply) apply.disabled = !(workspace && item);
  var clear = $("#lineagePickerClear");
  if (clear) clear.disabled = !view.pickWorkspaceId && !view.pickItemId;
}

function renderPicker() {
  renderWorkspaceList();
  renderItemList();
  updatePickerState();
}

function openPicker() {
  if (!apiReady()) return;
  var dialog = $("#lineagePickerDialog");
  if (!dialog) return;
  view.pickWorkspaceId = view.target ? view.target.workspace_id : "";
  view.pickItemId = view.target ? view.target.item_id : "";
  view.wsQuery = "";
  view.itemQuery = "";
  view.itemTypeFilter = "";
  var wsFilter = $("#lineageWsFilter");
  if (wsFilter) wsFilter.value = "";
  var itemFilter = $("#lineageItemFilter");
  if (itemFilter) itemFilter.value = "";
  var typeFilter = $("#lineageItemTypeFilter");
  if (typeFilter) {
    typeFilter.innerHTML = typeOptionsHtml();
    typeFilter.value = "";
  }
  renderPicker();
  if (!dialog.open) {
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
  }
  var scopeButton = $("#lineageScopeBtn");
  if (scopeButton) scopeButton.setAttribute("aria-expanded", "true");
  if (!view.loaded) {
    loadState().then(function () {
      if (view.pickWorkspaceId) ensureWorkspaceItems(view.pickWorkspaceId);
    });
  } else if (view.pickWorkspaceId) {
    ensureWorkspaceItems(view.pickWorkspaceId);
  }
  var search = $("#lineageWsFilter");
  if (search) search.focus();
}

function closePicker() {
  var dialog = $("#lineagePickerDialog");
  if (dialog) {
    if (typeof dialog.close === "function" && dialog.open) dialog.close();
    else dialog.removeAttribute("open");
  }
  var scopeButton = $("#lineageScopeBtn");
  if (scopeButton) scopeButton.setAttribute("aria-expanded", "false");
}

function applyPicker() {
  var workspace = workspaceById(view.pickWorkspaceId);
  var item = selectedItem();
  if (!workspace) {
    toast("Choose a workspace");
    return;
  }
  if (!item) {
    toast("Choose an item");
    return;
  }
  setTarget({
    workspace_id: workspace.id,
    workspace_name: workspace.name || workspace.label || "",
    item_id: item.id,
    item_name: item.name,
    item_type: item.type,
    node_type: item.node_type || ""
  });
  closePicker();
  toast("Lineage target updated");
}

function clearPicker() {
  view.pickWorkspaceId = "";
  view.pickItemId = "";
  view.wsQuery = "";
  view.itemQuery = "";
  view.itemTypeFilter = "";
  var wsFilter = $("#lineageWsFilter");
  if (wsFilter) wsFilter.value = "";
  var itemFilter = $("#lineageItemFilter");
  if (itemFilter) itemFilter.value = "";
  var typeFilter = $("#lineageItemTypeFilter");
  if (typeFilter) typeFilter.value = "";
  renderPicker();
  var first = $("#lineageWsList input");
  if (first) first.focus();
}

function onPickerChange(event) {
  var target = event.target;
  if (!target || !target.dataset) return;
  if (target.dataset.lineageWs) {
    var workspaceId = target.dataset.lineageWs;
    if (workspaceId !== view.pickWorkspaceId) view.pickItemId = "";
    view.pickWorkspaceId = workspaceId;
    renderPicker();
    ensureWorkspaceItems(workspaceId);
    return;
  }
  if (target.dataset.lineageItem) {
    view.pickItemId = target.dataset.lineageItem;
    renderPicker();
    return;
  }
  if (target.id === "lineageItemTypeFilter") {
    view.itemTypeFilter = target.value || "";
    renderItemList();
  }
}

function onPickerInput(event) {
  var target = event.target;
  if (!target) return;
  if (target.id === "lineageWsFilter") {
    view.wsQuery = target.value || "";
    renderWorkspaceList();
  } else if (target.id === "lineageItemFilter") {
    view.itemQuery = target.value || "";
    renderItemList();
  }
}

function onPickerClick(event) {
  var target = event.target;
  var dialog = $("#lineagePickerDialog");
  if (target === dialog) {
    closePicker();
    return;
  }
  if (!target || !target.closest) return;
  if (target.closest("#lineagePickerClose") || target.closest("#lineagePickerCancel")) {
    closePicker();
    return;
  }
  if (target.closest("#lineagePickerApply")) {
    applyPicker();
    return;
  }
  if (target.closest("#lineagePickerClear")) {
    clearPicker();
  }
}

// --------------------------------------------------------------- graph state
function setTarget(target) {
  view.target = target;
  state.lineageTarget = target;
  state.rootId = target.item_id;
  state.selectedId = target.item_id;
  state.lineageNodeType = "";
  state.lineageZoom = 1;
  state.lineagePanX = 0;
  state.lineagePanY = 0;
  state.lineageGraph = null;
  state.lineageData = null;
  state.lineageNodesLive = {};
  state.lineageLayout = null;
  var select = $("#lineageNodeType");
  if (select) {
    setSelectOptions("lineageNodeType", [{ value: "", label: "All types" }], null);
  }
  var layer = $("#lineageLayer");
  if (layer) layer.innerHTML = "";
  var svg = $("#lineageSvg");
  if (svg) setSvgVisible(svg, false);
  var detailPanel = $("#lineageDetailPanel");
  if (detailPanel) detailPanel.hidden = true;
  updateScopeText();
  loadGraph(false);
}

function scopeText() {
  if (!view.target) return "Choose a workspace and item";
  return (view.target.workspace_name || "Workspace") + " / " +
    (view.target.item_name || view.target.item_id);
}

function updateScopeText() {
  var el = $("#lineageScopeValue");
  if (!el) return;
  var text = scopeText();
  el.textContent = text;
  el.title = text;
}

function directionLabel(value) {
  if (value === "upstream") return "Upstream";
  if (value === "downstream") return "Downstream";
  return "Both";
}

function graphParams(refresh) {
  var target = view.target || {};
  var params = new URLSearchParams();
  params.set("workspace_id", target.workspace_id || "");
  params.set("item_id", target.item_id || "");
  params.set("item_type", target.item_type || "");
  params.set("item_name", target.item_name || "");
  params.set("direction", state.direction || "both");
  params.set("depth", String(state.depth || 3));
  if (refresh) params.set("refresh", "true");
  return params.toString();
}

function renderEmptyState(kind, title, text, buttonLabel) {
  var empty = $("#lineageEmpty");
  var svg = $("#lineageSvg");
  if (svg) setSvgVisible(svg, false);
  var detailPanel = $("#lineageDetailPanel");
  if (detailPanel && (kind === "none" || kind === "error" || kind === "loading")) {
    detailPanel.hidden = true;
  }
  if (!empty) return;
  empty.hidden = false;
  var titleEl = $("#lineageEmptyTitle");
  var textEl = $("#lineageEmptyText");
  var button = $("#lineageEmptyChoose");
  if (titleEl) titleEl.textContent = title || "No lineage selected";
  if (textEl) textEl.textContent = text || "";
  if (button) {
    button.hidden = !buttonLabel;
    button.textContent = buttonLabel || "Choose item";
  }
}

function loadGraph(refresh) {
  if (!view.target || !apiReady()) {
    renderEmptyState(
      "none",
      "No lineage selected",
      "Choose a workspace and item to trace its lineage.",
      "Choose item"
    );
    updateControls();
    return;
  }
  var seq = view.requestSeq + 1;
  view.requestSeq = seq;
  state.lineageLoading = true;
  updateControls();
  var summary = $("#lineageSummary");
  if (summary) summary.textContent = "Loading lineage...";
  if (!state.lineageGraph) {
    renderEmptyState(
      "loading",
      "Loading lineage...",
      "Reading upstream and downstream relations from Power BI Service.",
      ""
    );
  }
  api().get("/api/lineage/graph?" + graphParams(refresh)).then(function (data) {
    if (seq !== view.requestSeq) return;
    state.lineageLoading = false;
    applyGraph(data);
  }).catch(function (error) {
    if (seq !== view.requestSeq) return;
    state.lineageLoading = false;
    state.lineageGraph = null;
    state.lineageData = null;
    state.lineageNodesLive = {};
    state.lineageLayout = null;
    var layer = $("#lineageLayer");
    if (layer) layer.innerHTML = "";
    renderEmptyState(
      "error",
      "Lineage could not be loaded",
      error && error.message ? error.message : String(error),
      "Choose item"
    );
    var summary = $("#lineageSummary");
    if (summary) summary.textContent = "Lineage could not be loaded";
    reportError(error);
    updateControls();
  });
}

function applyGraph(data) {
  state.lineageData = data;
  state.lineageGraph = data.graph || null;
  state.lineageNodesLive = {};
  ((state.lineageGraph && state.lineageGraph.nodes) || []).forEach(function (node) {
    state.lineageNodesLive[node.id] = node;
  });
  state.rootId = String(
    (data.root && data.root.node_id) ||
    (state.lineageGraph && state.lineageGraph.root) ||
    (view.target && view.target.item_id) || ""
  );
  state.selectedId = state.rootId;
  state.lineageZoom = 1;
  state.lineagePanX = 0;
  state.lineagePanY = 0;
  state.lineageNodeType = "";
  var nodeTypes = data.node_types || [];
  var options = [{ value: "", label: "All types" }].concat(
    nodeTypes.map(function (type) {
      return { value: String(type), label: nodeTypeName(type) };
    })
  );
  setSelectOptions("lineageNodeType", options, null);
  renderGraph();
  renderDetail();
  updateGraphMeta();
  updateControls();
}

function updateGraphMeta() {
  var data = state.lineageData || {};
  var graph = state.lineageGraph || {};
  var nodes = graph.nodes || [];
  var edges = graph.edges || [];
  var rootChip = $("#lineageRootChip");
  if (rootChip) {
    var root = nodes.filter(function (node) {
      return node.id === state.rootId;
    })[0];
    rootChip.innerHTML = '<span class="dot"></span><span>' +
      (root ? "Root: " + escapeHtml(root.name || root.id) : "No root selected") +
      "</span>";
    rootChip.title = root ? "Root: " + (root.name || root.id) : "";
  }
  var summary = $("#lineageSummary");
  if (summary) {
    if (!nodes.length) {
      summary.textContent = "No lineage items.";
    } else {
      var bits = [
        fmtInt(nodes.length) + " nodes",
        "Upstream " + fmtInt(Number(data.upstream_count || 0)),
        "Downstream " + fmtInt(Number(data.downstream_count || 0)),
        fmtInt(edges.length) + " relationships",
        directionLabel(data.direction || state.direction)
      ];
      summary.textContent = bits.join(" \u00b7 ");
    }
  }
  var notice = $("#lineageNotice");
  if (notice) {
    var parts = [];
    var truncated = Number((data.graph && data.graph.truncated) ||
      data.truncated || 0);
    if (truncated) parts.push(fmtInt(truncated) + " nodes truncated");
    (data.warnings || []).forEach(function (warning) {
      parts.push(String(warning));
    });
    notice.textContent = parts.join(" \u00b7 ");
    notice.title = notice.textContent;
  }
  var updated = $("#lineageUpdated");
  if (updated) {
    updated.textContent = view.target ? "Live \u00b7 Fabric relations" : "";
    updated.title = "Live from Power BI Service (Fabric relations beta)";
  }
  var types = ((data.node_types || []).length ? data.node_types : []);
  var filterCount = $("#lineageFilterCount");
  if (filterCount) {
    if (!state.lineageNodeType) filterCount.textContent = "";
    else {
      var shown = nodes.filter(function (node) {
        return String(node.type || "") === state.lineageNodeType;
      }).length;
      filterCount.textContent = fmtInt(shown) + " / " + fmtInt(nodes.length);
    }
  }
  if (!types.length && filterCount) filterCount.textContent = "";
}

function updateControls() {
  var hasTarget = Boolean(view.target);
  var hasGraph = Boolean(state.lineageGraph && (state.lineageGraph.nodes || []).length);
  var loading = Boolean(state.lineageLoading);
  var reload = $("#lineageReloadBtn");
  if (reload) reload.disabled = !hasTarget || loading;
  var label = $("#lineageReloadLabel");
  if (label) label.textContent = loading ? "Loading..." : "Reload lineage";
  ["lineageExportCsv", "lineageExportSvg", "lineageExportPng"].forEach(function (id) {
    var button = $("#" + id);
    if (button) button.disabled = !hasGraph || loading;
  });
  var depthVal = $("#lineageDepthVal");
  if (depthVal) depthVal.textContent = (state.depth || 3) + " levels";
  var minus = $("#lineageDepthMinus");
  if (minus) minus.disabled = loading || Number(state.depth) <= 1;
  var plus = $("#lineageDepthPlus");
  if (plus) plus.disabled = loading || Number(state.depth) >= MAX_DEPTH;
  ["both", "upstream", "downstream"].forEach(function (value) {
    var button = document.querySelector('[data-lineage-dir="' + value + '"]');
    if (button) button.setAttribute("aria-pressed", String((state.direction || "both") === value));
  });
  var scope = $("#lineageScopeBtn");
  if (scope) scope.disabled = loading;
  updateScopeText();
}

// --------------------------------------------------------------- graph render
function lineageLayout(graph) {
  var nodes = (graph && graph.nodes) || [];
  if (!nodes.length) {
    return {
      positions: {},
      width: 780,
      height: 280,
      nodeW: LINEAGE_NODE_W,
      nodeH: LINEAGE_NODE_H
    };
  }
  var columns = nodes.map(function (node) { return Number(node.column || 0); });
  var rows = nodes.map(function (node) { return Number(node.row || 0); });
  var minCol = Math.min.apply(null, columns);
  var maxCol = Math.max.apply(null, columns);
  var minRow = Math.min.apply(null, rows);
  var maxRow = Math.max.apply(null, rows);
  var positions = {};
  nodes.forEach(function (node) {
    positions[node.id] = {
      x: 40 + (Number(node.column || 0) - minCol) * (LINEAGE_NODE_W + LINEAGE_COL_GAP),
      y: 34 + (Number(node.row || 0) - minRow) * (LINEAGE_NODE_H + LINEAGE_ROW_GAP)
    };
  });
  return {
    positions: positions,
    width: Math.max(780, 80 + (maxCol - minCol) * (LINEAGE_NODE_W + LINEAGE_COL_GAP) + LINEAGE_NODE_W),
    height: Math.max(280, 68 + (maxRow - minRow) * (LINEAGE_NODE_H + LINEAGE_ROW_GAP) + LINEAGE_NODE_H),
    nodeW: LINEAGE_NODE_W,
    nodeH: LINEAGE_NODE_H
  };
}

function visibleNodes(graph) {
  var nodes = (graph && graph.nodes) || [];
  if (!state.lineageNodeType) return nodes;
  return nodes.filter(function (node) {
    return String(node.type || "") === state.lineageNodeType;
  });
}

function renderGraph() {
  var graph = state.lineageGraph;
  var layer = $("#lineageLayer");
  var svg = $("#lineageSvg");
  var empty = $("#lineageEmpty");
  if (!layer || !svg) return;
  if (!graph || !(graph.nodes || []).length) {
    layer.innerHTML = "";
    state.lineageLayout = null;
    state.lineageBaseWidth = 780;
    state.lineageBaseHeight = 280;
    setSvgVisible(svg, false);
    if (empty) empty.hidden = false;
    applyLineageZoom();
    return;
  }
  var layout = lineageLayout(graph);
  state.lineageLayout = layout;
  state.lineageBaseWidth = layout.width;
  state.lineageBaseHeight = layout.height;
  var visible = {};
  visibleNodes(graph).forEach(function (node) { visible[node.id] = true; });
  var filtered = Boolean(state.lineageNodeType);
  var nodeW = layout.nodeW;
  var nodeH = layout.nodeH;
  var edges = "";
  (graph.edges || []).forEach(function (edge, index) {
    var from = layout.positions[edge.source];
    var to = layout.positions[edge.target];
    if (!from || !to) return;
    var forward = to.x > from.x;
    var x1 = from.x + (forward ? nodeW : 0);
    var x2 = to.x + (forward ? 0 : nodeW);
    var y1 = from.y + nodeH / 2;
    var y2 = to.y + nodeH / 2;
    var mid = (x1 + x2) / 2;
    var hidden = filtered && (!visible[edge.source] || !visible[edge.target]);
    edges += '<path class="edge' + (hidden ? " is-filtered" : "") +
      '" data-edge="' + index + '" d="M' + x1 + " " + y1 + " C" + mid + " " +
      y1 + ", " + mid + " " + y2 + ", " + x2 + " " + y2 +
      '" fill="none" marker-end="url(#arrow)"><title>' +
      escapeHtml(edge.type || "") + "</title></path>";
  });
  var markup = "";
  (graph.nodes || []).forEach(function (node) {
    var pos = layout.positions[node.id];
    if (!pos) return;
    var name = String(node.name || node.id);
    var type = String(node.type || "");
    var workspace = String(node.workspace || "");
    var hue = nodeHue(type);
    var hidden = filtered && !visible[node.id];
    var app = nodeIsApp(node);
    markup += '<g class="node lineage-node' + (hidden ? " is-filtered" : "") +
      (app ? " is-app" : "") +
      '" data-hue="' + hue + '" data-side="' + escapeHtml(node.side || "") +
      (app ? '" data-app="true' : "") +
      '" tabindex="0" role="button" data-id="' + escapeHtml(node.id) +
      '" aria-current="' + (node.id === state.rootId ? "true" : "false") +
      '" aria-label="' + escapeHtml(name) + ", " + escapeHtml(typeLabel(type)) +
      (app ? ", App backing report" : "") + '">' +
      "<title>" + escapeHtml(name) + " \u00b7 " + escapeHtml(typeLabel(type)) +
      (workspace ? " \u00b7 " + escapeHtml(workspace) : "") +
      (app ? " \u00b7 App backing report" : "") + "</title>" +
      '<rect class="node-halo" x="' + (pos.x - 3) + '" y="' + (pos.y - 3) +
      '" width="' + (nodeW + 6) + '" height="' + (nodeH + 6) + '" rx="10"></rect>' +
      '<rect class="node-box" x="' + pos.x + '" y="' + pos.y +
      '" width="' + nodeW + '" height="' + nodeH + '" rx="8"></rect>' +
      '<rect class="node-band" x="' + (pos.x + 1) + '" y="' + (pos.y + 1) +
      '" width="' + (nodeW - 2) + '" height="17" rx="7"></rect>' +
      '<rect class="node-band" x="' + (pos.x + 1) + '" y="' + (pos.y + 9) +
      '" width="' + (nodeW - 2) + '" height="9"></rect>' +
      '<path class="node-band-rule" d="M' + (pos.x + 1) + " " + (pos.y + 18) +
      "H" + (pos.x + nodeW - 1) + '"></path>' +
      nodeIconMarkup(hue, pos.x + 8, pos.y + 4) +
      '<text class="node-type" x="' + (pos.x + 21) + '" y="' + (pos.y + 12.6) + '">' +
      escapeHtml(nodeTypeLabel(type)) + "</text>" +
      (app ? appBadgeMarkup(pos, nodeW, nodeH) : "") +
      '<text class="node-name" x="' + (pos.x + 10) + '" y="' + (pos.y + 36) + '">' +
      escapeHtml(clipLabel(name, 25)) + "</text>" +
      '<text class="node-meta" x="' + (pos.x + 10) + '" y="' + (pos.y + 51) + '">' +
      escapeHtml(clipLabel(workspace, 27)) + "</text></g>";
  });
  layer.innerHTML = edges + markup;
  setSvgVisible(svg, true);
  if (empty) empty.hidden = true;
  updateGraphMeta();
  applySelection();
  applyLineageZoom();
}

function applySelection() {
  var graph = state.lineageGraph;
  if (!graph) return;
  var neighbours = {};
  (graph.edges || []).forEach(function (edge, index) {
    var selected = edge.source === state.selectedId || edge.target === state.selectedId;
    if (selected) {
      neighbours[edge.source] = true;
      neighbours[edge.target] = true;
    }
    var path = document.querySelector('#lineageLayer .edge[data-edge="' + index + '"]');
    if (path) path.classList.toggle("is-selected", selected);
  });
  $$("#lineageLayer .lineage-node").forEach(function (element) {
    var id = element.getAttribute("data-id");
    var side = element.getAttribute("data-side") || "";
    element.classList.toggle("is-sel", id === state.selectedId);
    element.classList.toggle("is-near", id !== state.selectedId && Boolean(neighbours[id]));
    var dim = (state.direction || "both") !== "both" && side &&
      side !== "root" && side !== state.direction;
    element.classList.toggle("is-muted", Boolean(dim));
  });
}

function renderDetail() {
  var panel = $("#lineageDetailPanel");
  var box = $("#lineageDetail");
  if (!panel || !box) return;
  var graph = state.lineageGraph;
  if (!graph || !(graph.nodes || []).length) {
    panel.hidden = true;
    box.innerHTML = "";
    return;
  }
  panel.hidden = false;
  var selected = state.lineageNodesLive[state.selectedId] ||
    state.lineageNodesLive[state.rootId] || {};
  var payload = selected.payload || {};
  var name = selected.name || payload.name || "(unnamed)";
  var type = payload.node_type || selected.type || "";
  var lower = String(type || "").toLowerCase();
  var isDatasource = lower === "datasource";
  var app = nodeIsApp(selected);
  var workspace = selected.workspace || payload.workspace_name || "";
  var workspaceId = selected.workspace_id || payload.workspace_id || "";
  var isRoot = state.selectedId === state.rootId;
  var neighbours = [];
  ((graph.edges || [])).forEach(function (edge) {
    if (edge.source === state.selectedId && state.lineageNodesLive[edge.target]) {
      neighbours.push(state.lineageNodesLive[edge.target]);
    } else if (edge.target === state.selectedId && state.lineageNodesLive[edge.source]) {
      neighbours.push(state.lineageNodesLive[edge.source]);
    }
  });
  var rows = [];
  function add(label, value) {
    if (value === undefined || value === null || value === "") return;
    rows.push("<dt>" + escapeHtml(label) + "</dt><dd>" + escapeHtml(String(value)) + "</dd>");
  }
  add("Type", typeLabel(type));
  if (app) add("Origin", "Power BI App (backing report)");
  if (isDatasource) {
    add("Source type", payload.datasource_type);
    add("Server", payload.server);
    add("Database", payload.database);
    add("Path/URL", payload.path_or_url);
    add("Gateway", payload.gateway_id);
  } else {
    add("Workspace", workspace);
  }
  add("Depth", isRoot ? 0 : selected.depth);
  add("Side", selected.side || "");
  add("Relation", payload.edge_type || (isRoot ? "Root" : ""));
  add("Node ID", selected.id || payload.node_id || state.selectedId);
  add("Workspace ID", isDatasource ? "" : workspaceId);
  var chips = neighbours.length
    ? neighbours.map(function (node) {
        return '<button class="chip chip-idle analysis-link" type="button" data-lineage-node="' +
          escapeHtml(node.id) + '">' + escapeHtml(node.name || node.id) + "</button>";
      }).join(" ")
    : '<span class="helper">No direct relationship.</span>';
  var url = "";
  if (!isDatasource && workspaceId && lower.indexOf("report") >= 0) {
    url = "https://app.powerbi.com/groups/" + encodeURIComponent(workspaceId) +
      "/reports/" + encodeURIComponent(selected.id || state.selectedId);
  } else if (!isDatasource && workspaceId && lower === "dashboard") {
    url = "https://app.powerbi.com/groups/" + encodeURIComponent(workspaceId) +
      "/dashboards/" + encodeURIComponent(selected.id || state.selectedId);
  }
  box.innerHTML =
    '<div class="detail-head"><div><div class="detail-name">' + escapeHtml(name) +
    (app ? ' <span class="chip chip-idle lineage-app-chip">App</span>' : "") + "</div>" +
    '<div class="helper">' + escapeHtml(typeLabel(type)) +
    (app ? " \u00b7 App backing report" : "") +
    (workspace && !isDatasource ? " \u00b7 " + escapeHtml(workspace) : "") + "</div></div>" +
    '<span class="row-inline">' +
    (url ? '<a class="btn btn-sm" href="' + escapeHtml(url) +
      '" target="_blank" rel="noopener">Open in Power BI</a>' : "") +
    '<button class="btn btn-sm" type="button" data-lineage-action="make-root"' +
    (isRoot || isDatasource ? " disabled" : "") + ">Set as root</button></span></div>" +
    '<dl class="kv">' + rows.join("") + "</dl>" +
    '<div class="dep-chips">' + chips + "</div>";
}

function selectNode(nodeId) {
  if (!state.lineageNodesLive[nodeId]) return;
  state.selectedId = nodeId;
  applySelection();
  renderDetail();
}

function makeRoot(nodeId) {
  var node = state.lineageNodesLive[nodeId];
  if (!node) return;
  if (String(node.type || "").toLowerCase() === "datasource") {
    toast("Datasource is not a workspace item");
    return;
  }
  var payload = node.payload || {};
  var workspaceId = node.workspace_id || payload.workspace_id || "";
  if (!workspaceId) workspaceId = view.target ? view.target.workspace_id : "";
  setTarget({
    workspace_id: workspaceId,
    workspace_name: node.workspace || payload.workspace_name || "",
    item_id: node.id,
    item_name: node.name || node.id,
    item_type: PICKER_TYPE_BY_NODE[String(node.type || "").toLowerCase()] || "",
    node_type: node.type || ""
  });
  toast("Lineage root updated");
}

// --------------------------------------------------------------- zoom/pan
function applyLineageZoom() {
  var svg = $("#lineageSvg");
  if (!svg) return;
  var baseWidth = state.lineageBaseWidth || 780;
  var baseHeight = state.lineageBaseHeight || 280;
  var zoom = state.lineageZoom || 1;
  var width = baseWidth / zoom;
  var height = baseHeight / zoom;
  var x = (baseWidth - width) / 2 + (state.lineagePanX || 0);
  var y = (baseHeight - height) / 2 + (state.lineagePanY || 0);
  svg.setAttribute("viewBox", x + " " + y + " " + width + " " + height);
  var label = $("#lineageZoomValue");
  if (label) label.textContent = Math.round(zoom * 100) + "%";
  var out = $("#lineageZoomOut");
  var inn = $("#lineageZoomIn");
  if (out) out.disabled = zoom <= 0.6;
  if (inn) inn.disabled = zoom >= 2.5;
}

function setZoom(value) {
  state.lineageZoom = Math.max(0.6, Math.min(2.5, value));
  applyLineageZoom();
}

// --------------------------------------------------------------- exports
function lineageSvgPalette() {
  function css(name, fallback) {
    var value = getComputedStyle(document.documentElement).getPropertyValue(name);
    return String(value || "").trim() || fallback;
  }
  return {
    background: css("--surface-2", "#1b212b"),
    card: css("--node-card", "#171d27"),
    border: css("--border-strong", "#3a4556"),
    text: css("--text", "#e9edf3"),
    text3: css("--text-3", "#7f8b9c"),
    arrow: css("--text-3", "#7f8b9c"),
    accent: css("--accent", "#f2c811"),
    accentInk: css("--accent-ink", "#1b1b1b"),
    hues: {
      db: css("--node-db", "#f0b44c"),
      flow: css("--node-flow", "#b49bff"),
      model: css("--node-model", "#8fb3ff"),
      table: css("--node-table", "#79c9ec"),
      measure: css("--node-measure", "#6fd6c4"),
      report: css("--node-report", "#63ce9b"),
      neutral: css("--node-neutral", "#b6c1d1")
    },
    soft: {
      db: css("--node-db-soft", "rgba(240,180,76,.16)"),
      flow: css("--node-flow-soft", "rgba(180,155,255,.16)"),
      model: css("--node-model-soft", "rgba(143,179,255,.16)"),
      table: css("--node-table-soft", "rgba(121,201,236,.16)"),
      measure: css("--node-measure-soft", "rgba(111,214,196,.16)"),
      report: css("--node-report-soft", "rgba(99,206,155,.16)"),
      neutral: css("--node-neutral-soft", "rgba(182,193,209,.14)")
    }
  };
}

function lineageSvgDocument() {
  var graph = state.lineageGraph;
  var layout = state.lineageLayout;
  if (!graph || !layout) return "";
  var palette = lineageSvgPalette();
  var visible = {};
  visibleNodes(graph).forEach(function (node) { visible[node.id] = true; });
  var nodeW = layout.nodeW;
  var nodeH = layout.nodeH;
  var width = layout.width;
  var height = layout.height;
  var edges = (graph.edges || []).filter(function (edge) {
    return visible[edge.source] && visible[edge.target];
  }).map(function (edge) {
    var from = layout.positions[edge.source];
    var to = layout.positions[edge.target];
    if (!from || !to) return "";
    var forward = to.x > from.x;
    var x1 = from.x + (forward ? nodeW : 0);
    var x2 = to.x + (forward ? 0 : nodeW);
    var y1 = from.y + nodeH / 2;
    var y2 = to.y + nodeH / 2;
    var mid = (x1 + x2) / 2;
    return '<path d="M' + x1 + " " + y1 + " C" + mid + " " + y1 + ", " + mid +
      " " + y2 + ", " + x2 + " " + y2 + '" fill="none" stroke="' +
      palette.border + '" stroke-width="1.4" marker-end="url(#lineagePageArrow)"/>';
  }).join("");
  var nodes = (graph.nodes || []).filter(function (node) {
    return visible[node.id];
  }).map(function (node) {
    var pos = layout.positions[node.id];
    if (!pos) return "";
    var hue = nodeHue(String(node.type || ""));
    var color = palette.hues[hue] || palette.hues.neutral;
    var soft = palette.soft[hue] || palette.soft.neutral;
    var name = String(node.name || node.id);
    var workspace = String(node.workspace || "");
    var app = nodeIsApp(node);
    return '<g transform="translate(' + pos.x + "," + pos.y + ')">' +
      '<rect width="' + nodeW + '" height="' + nodeH + '" rx="8" fill="' +
      palette.card + '" stroke="' + palette.border + '"/>' +
      '<path d="M0 18 V8 A8 8 0 0 1 8 0 H' + (nodeW - 8) +
      ' A8 8 0 0 1 ' + nodeW + ' 8 V18 Z" fill="' + soft + '"/>' +
      '<line x1="0" y1="18" x2="' + nodeW + '" y2="18" stroke="' + color +
      '" stroke-opacity="0.26"/>' +
      '<text x="10" y="12.6" font-family="Segoe UI, Arial, sans-serif" ' +
      'font-size="7.5" font-weight="600" letter-spacing="0.6" fill="' +
      color + '">' + escapeHtml(clipLabel(nodeTypeLabel(node.type), 32)) + "</text>" +
      (app
        ? '<rect x="' + (nodeW - 31) + '" y="4" width="27" height="10" rx="5" fill="' +
          palette.accent + '"/><text x="' + (nodeW - 17.5) + '" y="11.2" ' +
          'text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" ' +
          'font-size="6.5" font-weight="700" fill="' + palette.accentInk +
          '">APP</text>'
        : "") +
      '<text x="10" y="36" font-family="Segoe UI, Arial, sans-serif" ' +
      'font-size="11.5" font-weight="600" fill="' + palette.text + '">' +
      escapeHtml(clipLabel(name, 25)) + "</text>" +
      '<text x="10" y="51" font-family="Segoe UI, Arial, sans-serif" ' +
      'font-size="9" fill="' + palette.text3 + '">' +
      escapeHtml(clipLabel(workspace, 27)) + "</text></g>";
  }).join("");
  return '<svg xmlns="http://www.w3.org/2000/svg" width="' + width +
    '" height="' + height + '" viewBox="0 0 ' + width + " " + height + '">' +
    '<defs><marker id="lineagePageArrow" viewBox="0 0 8 8" refX="7" ' +
    'refY="4" markerWidth="6" markerHeight="6" orient="auto">' +
    '<path d="M0 0L8 4L0 8z" fill="' + palette.arrow + '"/></marker></defs>' +
    '<rect width="' + width + '" height="' + height + '" fill="' +
    palette.background + '"/>' +
    "<g>" + edges + "</g><g>" + nodes + "</g></svg>";
}

function pngData(svg) {
  return new Promise(function (resolve, reject) {
    var blob = new Blob([svg], { type: "image/svg+xml;charset=utf-8" });
    var url = URL.createObjectURL(blob);
    var image = new Image();
    image.onload = function () {
      try {
        var width = image.width || 1200;
        var height = image.height || 800;
        var scale = Math.min(1, 8000 / Math.max(width, height));
        var canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.round(width * scale));
        canvas.height = Math.max(1, Math.round(height * scale));
        var context = canvas.getContext("2d");
        context.drawImage(image, 0, 0, canvas.width, canvas.height);
        URL.revokeObjectURL(url);
        resolve(canvas.toDataURL("image/png"));
      } catch (error) {
        URL.revokeObjectURL(url);
        reject(error);
      }
    };
    image.onerror = function () {
      URL.revokeObjectURL(url);
      reject(new Error("SVG could not be rendered to PNG"));
    };
    image.src = url;
  });
}

function exportCsv() {
  if (!view.target || !state.lineageGraph) {
    toast("Load lineage first");
    return;
  }
  var body = {
    workspace_id: view.target.workspace_id,
    item_id: view.target.item_id,
    item_type: view.target.item_type || "",
    item_name: view.target.item_name || "",
    direction: state.direction || "both",
    depth: state.depth || 3
  };
  api().post("/api/lineage/export", body).then(function (data) {
    toast("CSV: " + data.path);
    api().post("/api/files/open", { path: data.path, mode: "open" }).catch(function () {});
  }).catch(reportError);
}

function exportImage(format) {
  if (!view.target || !state.lineageGraph) {
    toast("Load lineage first");
    return;
  }
  if (!visibleNodes(state.lineageGraph).length) {
    toast("No nodes match the current filter");
    return;
  }
  var svg = lineageSvgDocument();
  if (!svg) {
    toast("No lineage data");
    return;
  }
  var send = function (content) {
    api().post("/api/lineage/image", {
      workspace_id: view.target.workspace_id,
      item_id: view.target.item_id,
      item_type: view.target.item_type || "",
      item_name: view.target.item_name || "",
      direction: state.direction || "both",
      depth: state.depth || 3,
      format: format,
      content: content
    }).then(function (data) {
      toast(format.toUpperCase() + ": " + data.path);
      api().post("/api/files/open", { path: data.path, mode: "open" }).catch(function () {});
    }).catch(reportError);
  };
  if (format === "png") pngData(svg).then(send).catch(reportError);
  else send(svg);
}

// --------------------------------------------------------------- events
function renderAll() {
  renderPicker();
  updateControls();
  updateGraphMeta();
  if (!view.target) {
    renderEmptyState(
      "none",
      "No lineage selected",
      "Choose a workspace and item to trace its lineage.",
      "Choose item"
    );
  }
}

function onViewClick(event) {
  var target = event.target;
  if (!target || !target.closest) return;
  if (target.closest("#lineageScopeBtn") || target.closest("#lineageEmptyChoose")) {
    openPicker();
    return;
  }
  if (target.closest("#lineageReloadBtn")) {
    if (view.target) loadGraph(true);
    return;
  }
  if (target.closest("#lineageExportCsv")) {
    exportCsv();
    return;
  }
  if (target.closest("#lineageExportSvg")) {
    exportImage("svg");
    return;
  }
  if (target.closest("#lineageExportPng")) {
    exportImage("png");
    return;
  }
  var dir = target.closest("[data-lineage-dir]");
  if (dir) {
    var value = dir.getAttribute("data-lineage-dir");
    if (["both", "upstream", "downstream"].indexOf(value) < 0) return;
    if (value === (state.direction || "both")) return;
    state.direction = value;
    updateControls();
    if (view.target) loadGraph(false);
    return;
  }
  if (target.closest("#lineageDepthMinus") || target.closest("#lineageDepthPlus")) {
    var delta = target.closest("#lineageDepthPlus") ? 1 : -1;
    var next = Math.max(1, Math.min(MAX_DEPTH, Number(state.depth || 3) + delta));
    if (next === Number(state.depth)) return;
    state.depth = next;
    updateControls();
    if (view.target) loadGraph(false);
    return;
  }
  if (target.closest("#lineageZoomIn")) {
    setZoom((state.lineageZoom || 1) * 1.25);
    return;
  }
  if (target.closest("#lineageZoomOut")) {
    setZoom((state.lineageZoom || 1) / 1.25);
    return;
  }
  if (target.closest("#lineageZoomReset")) {
    state.lineagePanX = 0;
    state.lineagePanY = 0;
    setZoom(1);
    return;
  }
  var action = target.closest("[data-lineage-action]");
  if (action && action.getAttribute("data-lineage-action") === "make-root") {
    makeRoot(state.selectedId);
    return;
  }
  var neighbor = target.closest("[data-lineage-node]");
  if (neighbor) {
    selectNode(neighbor.getAttribute("data-lineage-node"));
  }
}

function onSvgClick(event) {
  if (state.lineageJustDragged) return;
  var node = event.target.closest(".lineage-node");
  if (node) selectNode(node.getAttribute("data-id"));
}

function onSvgDoubleClick(event) {
  var node = event.target.closest(".lineage-node");
  if (!node) return;
  makeRoot(node.getAttribute("data-id"));
}

function onSvgKeyDown(event) {
  if (event.key !== "Enter" && event.key !== " ") return;
  var node = event.target.closest(".lineage-node");
  if (!node) return;
  event.preventDefault();
  selectNode(node.getAttribute("data-id"));
}

function onViewChange(event) {
  var target = event.target;
  if (!target) return;
  if (target.id === "lineageNodeType") {
    state.lineageNodeType = getSelectValue("lineageNodeType") || "";
    renderGraph();
    return;
  }
}

function bindSvgPan() {
  var svg = $("#lineageSvg");
  if (!svg) return;
  svg.addEventListener("pointerdown", function (event) {
    if (event.button !== 0) return;
    state.lineageDrag = {
      x: event.clientX,
      y: event.clientY,
      panX: state.lineagePanX || 0,
      panY: state.lineagePanY || 0,
      pointerId: event.pointerId,
      moved: false
    };
  });
  svg.addEventListener("pointermove", function (event) {
    var drag = state.lineageDrag;
    if (!drag) return;
    var dx = event.clientX - drag.x;
    var dy = event.clientY - drag.y;
    if (!drag.moved) {
      if (Math.abs(dx) < 3 && Math.abs(dy) < 3) return;
      drag.moved = true;
      try { svg.setPointerCapture(drag.pointerId); } catch (error) { /* ignore */ }
      svg.classList.add("is-panning");
    }
    var rect = svg.getBoundingClientRect();
    var baseWidth = state.lineageBaseWidth || 780;
    var baseHeight = state.lineageBaseHeight || 280;
    var zoom = state.lineageZoom || 1;
    var scaleX = rect.width ? (baseWidth / zoom) / rect.width : 1;
    var scaleY = rect.height ? (baseHeight / zoom) / rect.height : 1;
    state.lineagePanX = drag.panX - dx * scaleX;
    state.lineagePanY = drag.panY - dy * scaleY;
    var limitX = baseWidth * 0.8;
    var limitY = baseHeight * 0.8;
    state.lineagePanX = Math.max(-limitX, Math.min(limitX, state.lineagePanX));
    state.lineagePanY = Math.max(-limitY, Math.min(limitY, state.lineagePanY));
    applyLineageZoom();
  });
  function endDrag(event) {
    var drag = state.lineageDrag;
    if (!drag) return;
    var moved = drag.moved;
    var pointerId = drag.pointerId;
    state.lineageDrag = null;
    svg.classList.remove("is-panning");
    try {
      if (svg.hasPointerCapture(pointerId)) svg.releasePointerCapture(pointerId);
    } catch (error) { /* ignore */ }
    if (moved) {
      state.lineageJustDragged = true;
      window.setTimeout(function () { state.lineageJustDragged = false; }, 0);
    }
  }
  svg.addEventListener("pointerup", endDrag);
  svg.addEventListener("pointercancel", endDrag);
}

export function lineageInit() {
  if (view.bound) return;
  var viewRoot = $("#view-lineage");
  var dialog = $("#lineagePickerDialog");
  if (!viewRoot || !dialog) return;
  view.bound = true;
  state.lineageLoaded = true;
  viewRoot.addEventListener("click", onViewClick);
  viewRoot.addEventListener("change", onViewChange);
  dialog.addEventListener("click", onPickerClick);
  dialog.addEventListener("change", onPickerChange);
  dialog.addEventListener("input", onPickerInput);
  dialog.addEventListener("close", function () {
    var scopeButton = $("#lineageScopeBtn");
    if (scopeButton) scopeButton.setAttribute("aria-expanded", "false");
  });
  var svg = $("#lineageSvg");
  if (svg) {
    svg.addEventListener("click", onSvgClick);
    svg.addEventListener("dblclick", onSvgDoubleClick);
    svg.addEventListener("keydown", onSvgKeyDown);
  }
  bindSvgPan();
  loadState();
  renderAll();
}

export function lineageRender() {
  renderGraph();
  renderDetail();
  updateGraphMeta();
  updateControls();
}
