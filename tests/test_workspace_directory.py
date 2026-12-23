"""Uji direktori workspace live dan client REST member (tanpa jaringan)."""

from __future__ import annotations

import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from core.auth import UserSession
from core.errors import ExtractionError
from core.powerbi_rest import PowerBIClient
from core.workspace_directory import (
    WorkspaceDirectory,
    clear_workspace_cache,
    get_directory,
    get_workspace,
    list_workspaces,
    resolve_names,
)
from tests.helpers import FakePowerBIClient, signed_in_user

WS_A = "11111111-1111-1111-1111-111111111111"
WS_B = "22222222-2222-2222-2222-222222222222"
WS_PERSONAL = "33333333-3333-3333-3333-333333333333"
DATASET_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"


class WorkspaceDirectoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.rows = [
            {"id": WS_A, "name": "Alpha", "type": "Workspace"},
            {"id": WS_B, "name": "Beta", "type": "Group"},
            {
                "id": WS_PERSONAL,
                "name": "PersonalWorkspace User",
                "type": "PersonalGroup",
            },
        ]
        self.datasets = {
            WS_A: [{"id": DATASET_A, "name": "Sales Model"}],
            WS_B: [],
            WS_PERSONAL: [],
        }
        self.principal = signed_in_user()

    def test_list_workspaces_filters_personal_by_default(self) -> None:
        directory = WorkspaceDirectory(
            self.principal,
            client_factory=lambda _p: FakePowerBIClient(
                self.rows, datasets=self.datasets
            ),
        )
        options = directory.list_workspaces()
        self.assertEqual([o.workspace_id for o in options], [WS_A, WS_B])
        self.assertEqual(options[0].label, "Alpha")
        all_options = directory.list_workspaces(include_personal=True)
        self.assertEqual(len(all_options), 3)
        self.assertIsNotNone(directory.get_workspace(WS_PERSONAL))

    def test_cache_refresh_and_clear(self) -> None:
        calls = {"workspaces": 0, "datasets": 0}

        class CountingClient(FakePowerBIClient):
            def workspaces(self):
                calls["workspaces"] += 1
                return super().workspaces()

            def datasets_in_group(self, workspace_id):
                calls["datasets"] += 1
                return super().datasets_in_group(workspace_id)

        directory = WorkspaceDirectory(
            self.principal,
            client_factory=lambda _p: CountingClient(
                self.rows, datasets=self.datasets
            ),
        )
        directory.list_workspaces()
        directory.list_workspaces()
        self.assertEqual(calls["workspaces"], 1)
        directory.list_workspaces(refresh=True)
        self.assertEqual(calls["workspaces"], 2)

        self.assertEqual(directory.datasets(WS_A)[0]["name"], "Sales Model")
        directory.datasets(WS_A)
        self.assertEqual(calls["datasets"], 1)
        directory.datasets(WS_A, refresh=True)
        self.assertEqual(calls["datasets"], 2)
        directory.clear()
        directory.list_workspaces()
        self.assertEqual(calls["workspaces"], 3)

    def test_resolve_names_and_errors(self) -> None:
        directory = WorkspaceDirectory(
            self.principal,
            client_factory=lambda _p: FakePowerBIClient(
                self.rows, datasets=self.datasets
            ),
        )
        self.assertEqual(
            directory.resolve_names(WS_A, DATASET_A),
            ("Alpha", "Sales Model"),
        )
        with self.assertRaises(ExtractionError) as missing_ws:
            directory.resolve_names("44444444-4444-4444-4444-444444444444", DATASET_A)
        self.assertIn("Workspace was not found", str(missing_ws.exception))
        with self.assertRaises(ExtractionError) as missing_ds:
            directory.resolve_names(WS_A, "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
        self.assertIn("Semantic model was not found", str(missing_ds.exception))

    def test_module_cache_and_clear(self) -> None:
        self.addCleanup(clear_workspace_cache)
        created: list[FakePowerBIClient] = []

        def factory(principal, **kwargs):
            client = FakePowerBIClient(self.rows, datasets=self.datasets)
            created.append(client)
            return client

        with patch("core.workspace_directory.PowerBIClient", side_effect=factory):
            clear_workspace_cache()
            options = list_workspaces(self.principal)
            again = list_workspaces(self.principal)
        self.assertEqual([o.workspace_id for o in options], [WS_A, WS_B])
        self.assertEqual(len(again), 2)
        self.assertEqual(len(created), 1)
        self.assertIsNotNone(get_workspace(self.principal, WS_A))
        self.assertEqual(
            resolve_names(self.principal, WS_A, DATASET_A),
            ("Alpha", "Sales Model"),
        )
        directory = get_directory(self.principal)
        self.assertIsInstance(directory, WorkspaceDirectory)
        clear_workspace_cache()


class PowerBIClientTests(unittest.TestCase):
    def test_workspaces_pagination_and_member_lists(self) -> None:
        class Response:
            def __init__(self, payload):
                self.status_code = 200
                self._payload = payload
                self.headers = {}
                self.content = b"x"

            def json(self):
                return self._payload

        class Session:
            def __init__(self):
                self.calls = []
                self.responses = [
                    Response(
                        {
                            "value": [{"id": WS_A, "name": "Alpha"}],
                            "@odata.nextLink": "https://api.powerbi.com/next",
                        }
                    ),
                    Response({"value": [{"id": WS_B, "name": "Beta"}]}),
                    Response({"value": [{"id": DATASET_A, "name": "Sales Model"}]}),
                    Response({"value": [{"id": "r1", "name": "Report"}]}),
                ]

            def request(self, method, url, headers=None, timeout=0, **kwargs):
                self.calls.append((method, url, dict(kwargs)))
                return self.responses.pop(0)

            def close(self):
                pass

        session = Session()
        principal = UserSession()
        principal.signed_in = True
        principal._credential = SimpleNamespace(
            get_token=lambda _scope: SimpleNamespace(
                token="token", expires_on=int(time.time()) + 3600
            )
        )
        client = PowerBIClient(principal, session=session)
        rows = client.workspaces()
        self.assertEqual([row["id"] for row in rows], [WS_A, WS_B])
        self.assertEqual(
            session.calls[1][1], "https://api.powerbi.com/next"
        )
        self.assertEqual(client.datasets_in_group(WS_A)[0]["name"], "Sales Model")
        self.assertEqual(client.reports_in_group(WS_A)[0]["name"], "Report")
        client.close()


if __name__ == "__main__":
    unittest.main()
