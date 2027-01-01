import { getSelectValue, setSelectOptions, setSelectValue } from "../core/combo.js";
import { $, $$, escapeHtml } from "../core/dom.js";
import { fmtInt, localDateTime } from "../core/format.js";
import { icon } from "../core/icons.js";
import { state } from "../core/state.js";
import { api, apiReady } from "../core/api.js";
import { toast, setChip } from "../core/ui.js";
import { addLog, startJob, reportError } from "../core/jobs.js";

  var PARTITION_CHEVRON = icon("chevron-right", "od-icon", 2);

  // -- Partisi ------------------------------------------------------------
  function partitionRows() {
    return (state.partitions && state.partitions.partitions) || [];
  }

  function partitionSelectedRows() {
    return partitionRows().filter(function (_row, index) {
      return Boolean(state.partitionSelected[index]);
    });
  }

  function partitionTime(value) {
    return localDateTime(value) || "-";
  }

  function partitionRefreshLabel(value) {
    var select = $("#partitionRefreshType");
    if (!select) return value;
    var option = select.options[select.selectedIndex];
    return option ? option.textContent : value;
  }

  function partitionUnique(items, field) {
    var seen = {};
    items.forEach(function (item) {
      var value = String(item.row[field] || "").trim();
      if (value) seen[value] = true;
    });
    return Object.keys(seen).sort();
  }

  function partitionLatest(items, field) {
    var values = items
      .map(function (item) { return String(item.row[field] || ""); })
      .filter(Boolean)
      .sort();
    return values.length ? values[values.length - 1] : "";
  }

  function partitionGroups() {
    var groups = [];
    var byTable = {};
    partitionRows().forEach(function (row, index) {
      var table = String(row.table || "");
      if (!byTable[table]) {
        byTable[table] = { table: table, items: [] };
        groups.push(byTable[table]);
      }
      byTable[table].items.push({ row: row, index: index });
    });
    return groups;
  }

  function partitionGroupSummary(group) {
    var rows = group.items.map(function (item) { return item.row; });
    var total = rows.reduce(function (sum, row) {
      return sum + (Number(row.rows) || 0);
    }, 0);
    var hasRows = rows.some(function (row) { return row.rows != null; });
    var ranges = group.items
      .map(function (item) {
        return {
          start: String(item.row.range_start || ""),
          end: String(item.row.range_end || "")
        };
      })
      .filter(function (item) { return item.start || item.end; })
      .sort(function (left, right) {
        return (left.start || left.end).localeCompare(right.start || right.end);
      });
    var range = ranges.length
      ? (ranges[0].start || ranges[0].end) + " – " +
        (ranges[ranges.length - 1].end || ranges[ranges.length - 1].start)
      : "";
    var incremental = rows.some(function (row) {
      var type = String(row.source_type || "").toLowerCase();
      return type.indexOf("policy") !== -1 || Boolean(row.range_start) ||
        Boolean(row.range_end);
    });
    return {
      count: rows.length,
      rows: hasRows ? total : null,
      range: range,
      modes: partitionUnique(group.items, "mode"),
      sources: partitionUnique(group.items, "source_type"),
      states: partitionUnique(group.items, "state"),
      lastProcessed: partitionLatest(group.items, "last_processed"),
      modified: partitionLatest(group.items, "modified"),
      incremental: incremental
    };
  }

  function partitionGroupRow(group, summary, selectedCount, open) {
    var checked = selectedCount === summary.count;
    var indeterminate = selectedCount > 0 && !checked;
    var badge = summary.count + " " + (summary.count === 1 ? "partition" : "partitions");
    var incremental = summary.incremental
      ? '<span class="chip chip-accent partition-badge">' + "Incremental" + "</span>"
      : "";
    return '<tr class="group-row partition-group" data-part-table="' +
      escapeHtml(group.table) + '">' +
      '<td><input type="checkbox" class="partition-group-check" data-part-table="' +
      escapeHtml(group.table) + '" aria-label="' +
      escapeHtml("Select all partitions of " + group.table) + '"' +
      (checked ? " checked" : "") +
      (indeterminate ? ' data-indeterminate="1"' : "") + "></td>" +
      '<td class="cell-name"><div class="partition-group-name" data-part-toggle="' +
      escapeHtml(group.table) + '">' +
      '<button type="button" class="row-toggle" data-part-toggle="' +
      escapeHtml(group.table) + '" aria-expanded="' + (open ? "true" : "false") +
      '" aria-label="' + escapeHtml(open ? "Collapse " : "Expand ") +
      escapeHtml(group.table) + '">' + PARTITION_CHEVRON + "</button>" +
      "<span>" + escapeHtml(group.table) + "</span>" + incremental +
      '<span class="partition-count">' + escapeHtml(badge) + "</span>" +
      "</div></td>" +
      '<td class="cell-muted">—</td>' +
      "<td class=\"cell-num\">" +
      (summary.rows == null ? "-" : fmtInt(summary.rows)) + "</td>" +
      "<td>" + escapeHtml(summary.range || "-") + "</td>" +
      "<td>" + escapeHtml(summary.modes.join(", ") || "-") + "</td>" +
      "<td>" + escapeHtml(summary.sources.join(", ") || "-") + "</td>" +
      "<td>" + escapeHtml(summary.states.join(", ") || "-") + "</td>" +
      "<td>" + escapeHtml(partitionTime(summary.lastProcessed)) + "</td>" +
      "<td>" + escapeHtml(partitionTime(summary.modified)) + "</td></tr>";
  }

  function partitionItemRow(row, index, child) {
    var selected = Boolean(state.partitionSelected[index]);
    var rowsText = row.rows == null ? "-" : fmtInt(row.rows);
    var range = row.range || "-";
    var rangeTitle = row.range_source
      ? "Range source: " + row.range_source
      : "";
    return '<tr class="partition-item' + (child ? " partition-child" : "") +
      (selected ? " is-selected" : "") + '" data-part-index="' + index +
      '" data-level="' + (child ? 1 : 0) + '">' +
      '<td><input type="checkbox" class="partition-check" data-index="' + index +
      '" aria-label="' + escapeHtml("Select partition " + row.table + " / " + row.partition) +
      '"' + (selected ? " checked" : "") + "></td>" +
      '<td class="cell-name" title="' + escapeHtml(row.table || "") + '">' +
      escapeHtml(child ? "" : (row.table || "")) + "</td>" +
      '<td class="cell-name' + (child ? " partition-indent" : "") +
      '" title="' + escapeHtml(row.partition || "") + '">' +
      escapeHtml(row.partition || "") + "</td>" +
      '<td class="cell-num">' + rowsText + "</td>" +
      '<td title="' + escapeHtml(rangeTitle) + '">' + escapeHtml(range) + "</td>" +
      "<td>" + escapeHtml(row.mode || "-") + "</td>" +
      "<td>" + escapeHtml(row.source_type || "-") + "</td>" +
      "<td>" + escapeHtml(row.state || "-") + "</td>" +
      "<td>" + escapeHtml(partitionTime(row.last_processed)) + "</td>" +
      "<td>" + escapeHtml(partitionTime(row.modified)) + "</td>" +
      "</tr>";
  }

  export function partitionLoadState() {
    if (!apiReady()) return Promise.resolve("The local API is not ready.");
    var previousWorkspace = getSelectValue("partitionWsSelect");
    return api().get("/api/partitions/state").then(function (data) {
      state.partitionStateLoaded = true;
      setSelectOptions(
        "partitionWsSelect",
        (data.workspaces || []).map(function (item) {
          return { value: item.id, label: item.label, data: item };
        }),
        "Choose a workspace."
      );
      var nextWorkspace = getSelectValue("partitionWsSelect");
      if (!nextWorkspace || nextWorkspace !== previousWorkspace) {
        setSelectOptions("partitionDatasetSelect", [], "Choose a semantic model.");
        state.partitions = null;
        state.partitionLoaded = false;
        state.partitionSelected = {};
        state.partitionOpen = {};
      }
      var missing = data.credentials_missing || [];
      setChip(
        $("#partitionSourceChip"),
        missing.length ? "warn" : "idle",
        missing.length
          ? "Not signed in"
          : "Not loaded"
      );
      $("#partitionHint").textContent = (data.hint) || "";
      partitionRender();
      if (!(data.workspaces || []).length) {
        return data.hint || "No workspaces available. Sign in from Settings.";
      }
      return data;
    }).catch(function (error) {
      addLog("Partition catalog could not be read: " + error.message, "warn");
      return error.message || "Partition workspaces could not be read.";
    });
  }

  export function partitionLoadDatasets(keep) {
    var workspaceId = getSelectValue("partitionWsSelect");
    var previousDataset = getSelectValue("partitionDatasetSelect");
    if (!keep) {
      state.partitions = null;
      state.partitionLoaded = false;
      state.partitionSelected = {};
      state.partitionOpen = {};
    }
    if (!workspaceId || !apiReady()) {
      setSelectOptions("partitionDatasetSelect", [], "Choose a semantic model.");
      if (!keep) partitionRender();
      return Promise.resolve("Choose a workspace first.");
    }
    if (!keep) setSelectOptions("partitionDatasetSelect", [], "Loading semantic models.");
    return api().get(
      "/api/partitions/workspaces/" + encodeURIComponent(workspaceId) + "/datasets"
    ).then(function (data) {
      var datasets = data.datasets || [];
      setSelectOptions(
        "partitionDatasetSelect",
        datasets.map(function (item) {
          return { value: item.id, label: item.name, data: item };
        }),
        "Choose a semantic model."
      );
      if (keep && previousDataset) {
        var exists = datasets.some(function (item) {
          return String(item.id) === String(previousDataset);
        });
        if (exists) setSelectValue("partitionDatasetSelect", previousDataset);
      }
      partitionRender();
      if (!datasets.length) {
        return "This workspace has no readable semantic models.";
      }
      return data;
    }).catch(function (error) {
      if (!keep) setSelectOptions("partitionDatasetSelect", [], "Choose a semantic model.");
      reportError(error);
      return error.message || "Semantic models could not be loaded.";
    });
  }

  function partitionApply(result) {
    state.partitions = result;
    state.partitionLoaded = true;
    state.partitionSelected = {};
    var rows = partitionRows();
    var tables = {};
    rows.forEach(function (row) { tables[row.table] = true; });
    // Pertahankan grup yang sedang terbuka saat inventaris dimuat ulang.
    Object.keys(state.partitionOpen).forEach(function (key) {
      if (!tables[key]) delete state.partitionOpen[key];
    });
    var stamp = partitionTime(result.loaded_at);
    $("#partitionSummary").textContent =
      fmtInt(rows.length) + " partitions · " +
      fmtInt(Object.keys(tables).length) + " tables · " + stamp;
    setChip($("#partitionSourceChip"), "ok", "Loaded via XMLA");
    var warnings = result.warnings || [];
    $("#partitionHint").textContent = warnings.length
      ? warnings.map(tr).join(" · ")
      : "Inventory loaded. Select partitions, choose a refresh type, then process.";
    partitionRender();
  }

  export function partitionRender() {
    var rows = partitionRows();
    var wrap = $("#partitionTableWrap");
    var empty = $("#partitionEmptyState");
    var count = partitionSelectedRows().length;
    $("#processSelectedPartitions").disabled = count === 0;
    $("#partitionSelectionSummary").textContent = count
      ? fmtInt(count) + (count === 1 ? " partition selected" : " partitions selected")
      : "No partitions selected";
    $("#partitionSelectAll").checked = rows.length > 0 && count === rows.length;
    $("#partitionSelectAll").indeterminate = count > 0 && count < rows.length;
    if (!rows.length) {
      wrap.hidden = true;
      empty.hidden = false;
      $("#partitionSummary").textContent = state.partitionLoaded
        ? "No partitions found"
        : "Not loaded yet";
      return;
    }
    wrap.hidden = false;
    empty.hidden = true;
    $("#partitionBody").innerHTML = partitionGroups().map(function (group) {
      if (group.items.length === 1) {
        return partitionItemRow(group.items[0].row, group.items[0].index, false);
      }
      var summary = partitionGroupSummary(group);
      var selectedCount = group.items.filter(function (item) {
        return Boolean(state.partitionSelected[item.index]);
      }).length;
      var open = Boolean(state.partitionOpen[group.table]);
      var html = partitionGroupRow(group, summary, selectedCount, open);
      if (open) {
        group.items.forEach(function (item) {
          html += partitionItemRow(item.row, item.index, true);
        });
      }
      return html;
    }).join("");
    $$("#partitionBody .partition-group-check").forEach(function (input) {
      input.indeterminate = input.getAttribute("data-indeterminate") === "1";
    });
    if (!state.partitionLoaded) {
      $("#partitionSummary").textContent = "Not loaded yet";
    }
  }

  export function partitionToggleTable(table) {
    if (!table) return;
    state.partitionOpen[table] = !state.partitionOpen[table];
    partitionRender();
  }

  export function partitionSelectTable(table, checked) {
    partitionGroups().forEach(function (group) {
      if (group.table !== table) return;
      group.items.forEach(function (item) {
        if (checked) state.partitionSelected[item.index] = true;
        else delete state.partitionSelected[item.index];
      });
    });
    partitionRender();
  }

  export function partitionSetAllOpen(open) {
    partitionGroups().forEach(function (group) {
      if (group.items.length < 2) return;
      if (open) state.partitionOpen[group.table] = true;
      else delete state.partitionOpen[group.table];
    });
    partitionRender();
  }

  export function partitionToggleAll(checked) {
    state.partitionSelected = {};
    if (checked) {
      partitionRows().forEach(function (_row, index) {
        state.partitionSelected[index] = true;
      });
    }
    partitionRender();
  }

  export function partitionOpenConfirm() {
    var selected = partitionSelectedRows();
    if (!selected.length) {
      toast("Select at least one partition first");
      return;
    }
    $("#partitionDialogCount").textContent =
      fmtInt(selected.length) +
      (selected.length === 1
        ? " partition will be processed."
        : " partitions will be processed.");
    $("#partitionDialogTargets").innerHTML = selected.map(function (row) {
      return "<div>" + escapeHtml(row.table + " / " + row.partition) + "</div>";
    }).join("");
    $("#partitionDialogType").textContent =
      "Refresh type: " + partitionRefreshLabel(getSelectValue("partitionRefreshType"));
    $("#partitionConfirmCheck").checked = false;
    $("#partitionConfirmText").value = "";
    $("#partitionConfirmError").hidden = true;
    $("#partitionConfirmError").textContent = "";
    $("#partitionDialog").showModal();
    $("#partitionConfirmText").focus();
  }

  export function partitionCloseDialog() {
    var dialog = $("#partitionDialog");
    if (dialog.open) dialog.close();
  }

  export function partitionConfirmProcess() {
    if (!$("#partitionConfirmCheck").checked) {
      $("#partitionConfirmError").textContent =
        "Check the acknowledgement first.";
      $("#partitionConfirmError").hidden = false;
      return;
    }
    if ($("#partitionConfirmText").value.trim().toUpperCase() !== "PROCESS") {
      $("#partitionConfirmError").textContent = "Type PROCESS to confirm.";
      $("#partitionConfirmError").hidden = false;
      return;
    }
    var selected = partitionSelectedRows();
    if (!selected.length) {
      partitionCloseDialog();
      toast("Select at least one partition first");
      return;
    }
    partitionCloseDialog();
    state.partitionRunning = true;
    startJob({
      kind: "partitions-refresh",
      path: "/api/partitions/refresh",
      body: {
        workspace_id: getSelectValue("partitionWsSelect"),
        dataset_id: getSelectValue("partitionDatasetSelect"),
        refresh_type: getSelectValue("partitionRefreshType"),
        confirmation: "PROCESS",
        targets: selected.map(function (row) {
          return { table: row.table, partition: row.partition };
        })
      },
      label: "Refresh partitions",
      button: $("#processSelectedPartitions"),
      onDone: function (snapshot) {
        state.partitionRunning = false;
        if (snapshot.result) {
          partitionApply(snapshot.result);
          toast(((snapshot.result.refresh || {}).message) ||
            "Partition refresh completed.");
        }
      }
    });
  }

  export function partitionLoadInventory() {
    var workspaceId = getSelectValue("partitionWsSelect");
    var datasetId = getSelectValue("partitionDatasetSelect");
    if (!workspaceId || !datasetId) {
      toast("Choose a workspace and semantic model first");
      return;
    }
    state.partitionRunning = true;
    startJob({
      kind: "partitions-inventory",
      path: "/api/partitions/inventory",
      body: { workspace_id: workspaceId, dataset_id: datasetId },
      label: "Load partition inventory",
      button: $("#reloadPartitions"),
      onDone: function (snapshot) {
        if (snapshot.result) partitionApply(snapshot.result);
      }
    });
  }
