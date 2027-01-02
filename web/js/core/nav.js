// Navigasi halaman dan indikator fase alur Generate TSD.
// Loader per halaman didaftarkan app.js supaya modul view tidak saling impor.

import { $, $$ } from "./dom.js";
import { state } from "./state.js";

var NEWLINE = String.fromCharCode(10);

var hooks = {
  partitions: function () {},
  compare: function () {},
  backup: function () {},
  tableSources: function () {},
  lineage: function () {},
  settings: function () {}
};

export function configureNav(next) {
  hooks = Object.assign({}, hooks, next || {});
}

export function openSettings() {
  hooks.settings();
}

export function tsdAvailable() {
  var only = $("#extractionOnly");
  return !state.batchMode && !(only && only.checked);
}

export function applyWorkflowPhases() {
  var workbooksOnly = !tsdAvailable();
  var hasReport = Boolean(state.extractReady) ||
    Boolean(state.tsd && state.tsd.checklist && state.tsd.checklist.report);
  var hasResult = Boolean(state.tsdLastResult);
  var shotsField = $("#shotEnabled");
  var shotsActive = Boolean(shotsField && shotsField.checked && !shotsField.disabled);
  var shotsState = $("#phaseStateShots");
  if (shotsState) {
    if (workbooksOnly) {
      shotsState.textContent = "Not used";
    } else if (shotsActive) {
      shotsState.textContent = hasResult && state.tsdLastResult.screenshot_root
        ? "Captured"
        : (state.tsdRunning ? "Capturing…" : "Will run");
    } else if (shotsField && shotsField.disabled) {
      shotsState.textContent = state.source === "desktop"
        ? "Service only"
        : "Choose a report";
    } else {
      shotsState.textContent = "Not selected";
    }
  }
  var docState = $("#phaseStateDoc");
  if (docState && !state.tsdRunning) {
    if (workbooksOnly) docState.textContent = "Not used";
    else if (hasResult) docState.textContent = "Document ready";
    else if (state.tsdFailed) docState.textContent = "Failed";
    else if (hasReport) docState.textContent = "Ready";
    else docState.textContent = "Waiting for extraction";
  }
  var lock = $("#tsdLock");
  if (lock) lock.hidden = !workbooksOnly && (tsdAvailable() || hasReport);
  $$("#metaSteps [data-meta-step]").forEach(function (button) {
    var active = button.dataset.metaStep === state.metaStep;
    button.classList.toggle("is-active", active);
    if (active) button.setAttribute("aria-current", "step");
    else button.removeAttribute("aria-current");
    var step = button.closest(".tsd-step");
    if (step) step.classList.toggle("is-active", active);
  });
}

export function showView(name) {
  if (!name || !$("#view-" + name)) return;
  state.view = name;
  $$(".view").forEach(function (section) {
    section.hidden = section.id !== "view-" + name;
  });
  $$(".nav-item").forEach(function (button) {
    if (button.dataset.view === name) {
      button.setAttribute("aria-current", "page");
    } else {
      button.removeAttribute("aria-current");
    }
  });
  $("#viewScroll").scrollTop = 0;
  var heading = $("#view-" + name + " .view-title");
  if (heading) heading.focus({ preventScroll: true });
  applyWorkflowPhases();
  if (name === "partisi" && !state.partitionStateLoaded) {
    hooks.partitions();
  }
  if (name === "compare" && !state.compareLoaded) {
    hooks.compare();
  }
  if (name === "backup" && !(state.backup && state.backup.loaded)) {
    hooks.backup();
  }
  if (name === "table-sources" && !state.tableSourcesLoaded) {
    hooks.tableSources();
  }
  if (name === "lineage" && !state.lineageLoaded) {
    hooks.lineage();
  }
}

export { NEWLINE };
