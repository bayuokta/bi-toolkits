"""Helper bersama untuk tes (identitas user tiruan)."""

from __future__ import annotations

from typing import Any

from core.auth import UserSession


def signed_in_user() -> UserSession:
    """Sesi user 365 yang sudah login, tanpa browser/token nyata."""
    session = UserSession()
    session.signed_in = True
    session.account = "tester@example.com"
    return session


def use_user(store: Any) -> UserSession:
    """Ganti ``store.auth`` dengan sesi user tiruan (tanpa service principal)."""
    clear_workspace_cache()
    session = signed_in_user()
    store.auth = lambda: session
    return session


from core import workspace_directory as _workspace_directory
from core.workspace_directory import WorkspaceDirectory, clear_workspace_cache


class FakePowerBIClient:
    """Client REST tiruan untuk direktori workspace pada pengujian."""

    def __init__(
        self, workspaces=None, datasets=None, reports=None, dashboards=None,
        dataflows=None,
    ) -> None:
        self._workspaces = list(workspaces or [])
        self._datasets = dict(datasets or {})
        self._reports = dict(reports or {})
        self._dashboards = dict(dashboards or {})
        self._dataflows = dict(dataflows or {})

    def workspaces(self):
        return [dict(row) for row in self._workspaces]

    def datasets_in_group(self, workspace_id):
        return [dict(row) for row in self._datasets.get(str(workspace_id), [])]

    def reports_in_group(self, workspace_id):
        return [dict(row) for row in self._reports.get(str(workspace_id), [])]

    def dashboards_in_group(self, workspace_id):
        return [dict(row) for row in self._dashboards.get(str(workspace_id), [])]

    def dataflows_in_group(self, workspace_id):
        return [dict(row) for row in self._dataflows.get(str(workspace_id), [])]

    def close(self) -> None:
        pass


def install_workspace_directory(
    principal,
    workspaces,
    *,
    datasets=None,
    reports=None,
):
    """Pasang WorkspaceDirectory palsu di cache proses (untuk uji)."""
    clear_workspace_cache()
    directory = WorkspaceDirectory(
        principal,
        client_factory=lambda _principal: FakePowerBIClient(
            workspaces, datasets=datasets, reports=reports
        ),
    )
    with _workspace_directory._DIRECTORY_LOCK:
        _workspace_directory._DIRECTORIES[
            _workspace_directory._principal_key(principal)
        ] = directory
    return directory


def workspace_rows(*names_or_pairs):
    """Buat baris workspace REST dari pasangan (id, name) atau nama saja."""
    rows = []
    for index, item in enumerate(names_or_pairs, start=1):
        if isinstance(item, (tuple, list)):
            workspace_id, name = str(item[0]), str(item[1])
        else:
            workspace_id = f"11111111-2222-3333-4444-{index:012d}"
            name = str(item)
        rows.append({"id": workspace_id, "name": name, "type": "Workspace", "state": "Active"})
    return rows
