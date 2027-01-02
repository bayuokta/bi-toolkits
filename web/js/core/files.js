// Status berkas output dan pemilih folder. Penjelajah folder tetap di app.js
// dan dipanggil lewat hook supaya modul ini tidak bergantung pada UI dialog.

import { api, apiReady } from "./api.js";
import { addLog } from "./jobs.js";
import { state } from "./state.js";

var hooks = {
  browse: function () {},
  changed: function () {}
};

export function configureFiles(next) {
  hooks = Object.assign({}, hooks, next || {});
}

export function parentDir(path) {
  var text = String(path || "");
  var index = Math.max(text.lastIndexOf("\\"), text.lastIndexOf("/"));
  return index > 1 ? text.slice(0, index) : "";
}

export function renderOutputs(data) {
  state.outputs = data;
  var folder = document.getElementById("outFolder");
  if (folder) folder.value = data.folder || "";
  hooks.changed(data);
}

export function loadOutputs() {
  if (!apiReady()) return;
  api().get("/api/files/outputs").then(renderOutputs).catch(function (error) {
    addLog("Output status could not be read: " + error.message, "warn");
  });
}

export function openFolderPicker(start, onChoose) {
  state.pickKind = "dir";
  state.pickExt = "";
  state.pickFile = null;
  state.pickCallback = onChoose || null;
  state.pickDir = "";
  var dialog = document.getElementById("folderDialog");
  if (!dialog.open) dialog.showModal();
  hooks.browse(start || "");
}
