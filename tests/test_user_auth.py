"""Uji autentikasi akun 365, katalog report, dan snapshot bersama."""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from core.auth import (
    EntraTokens,
    ServicePrincipal,
    UserSession,
    clear_token_cache,
    reset_user_session,
    token_cache_dir,
    user_session,
)
from core.errors import ExtractionError
from core.tom_client import build_connection_string
from core.xmla_client import interactive_connection_string
from server.settings_store import SettingsStore


class _Access:
    token = "header.payload.signature"
    expires_on = int(time.time()) + 3600


class _Credential:
    def __init__(self) -> None:
        self.scopes: list[str] = []

    def get_token(self, scope: str) -> _Access:
        self.scopes.append(scope)
        return _Access()


class UserSessionTests(unittest.TestCase):
    def tearDown(self) -> None:
        reset_user_session()

    def test_sign_in_and_cache_tokens(self) -> None:
        session = UserSession()
        fake = _Credential()
        session._credential = fake
        session.sign_in()
        self.assertTrue(session.signed_in)
        self.assertTrue(session.is_complete)
        self.assertEqual(session.missing, [])
        self.assertEqual(len(fake.scopes), 2)
        first = session.get("scope-a")
        second = session.get("scope-a")
        self.assertIs(first, second)
        session.sign_out(clear_cache=False)
        self.assertFalse(session.signed_in)

    def test_not_signed_in_raises(self) -> None:
        session = UserSession()
        with self.assertRaises(ExtractionError):
            session.validate()
        self.assertEqual(session.missing, ["sign-in"])

    def test_configure_tenant_resets_session(self) -> None:
        session = UserSession()
        session._credential = _Credential()
        session.sign_in()
        session.configure("other-tenant")
        self.assertFalse(session.signed_in)
        self.assertEqual(session.tenant_id, "other-tenant")

    def test_entra_tokens_delegates_to_user_session(self) -> None:
        session = UserSession()
        session._credential = _Credential()
        session.sign_in()
        tokens = EntraTokens(session)
        self.assertEqual(tokens.get("scope-x").value, _Access.token)
        self.assertEqual(tokens.provider("scope-x").get_token(), _Access.token)

    def test_service_principal_still_uses_client_credentials(self) -> None:
        principal = ServicePrincipal.from_values("t", "c", "s")
        tokens = EntraTokens(principal)
        self.assertIsNone(tokens._user)


class TokenCacheTests(unittest.TestCase):
    def tearDown(self) -> None:
        reset_user_session()

    def test_token_cache_dir_uses_localappdata_on_windows(self) -> None:
        local = r"C:\Users\tester\AppData\Local"
        with patch.dict("os.environ", {"LOCALAPPDATA": local}):
            with patch("sys.platform", "win32"):
                path = token_cache_dir()
        self.assertEqual(path, Path(local) / ".IdentityService")

    def test_clear_token_cache_removes_only_named_files(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            targets = [
                root / "bi-tools.nocae",
                root / "bi-tools.cae",
                root / "bi-tools.nocae.lockfile",
            ]
            for path in targets:
                path.write_text("x", encoding="utf-8")
            keep = root / "other.nocae"
            keep.write_text("x", encoding="utf-8")

            removed = clear_token_cache("bi-tools", root)

            self.assertEqual(len(removed), len(targets))
            for path in targets:
                self.assertFalse(path.exists(), path.name)
            self.assertTrue(keep.exists())

    def test_sign_out_clears_persistent_cache(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cache = root / "bi-tools.nocae"
            cache.write_text("x", encoding="utf-8")

            session = UserSession()
            with patch("core.auth.token_cache_dir", return_value=root):
                session.sign_out()

            self.assertFalse(cache.exists())

    def test_reset_user_session_keeps_persistent_cache(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cache = root / "bi-tools.nocae"
            cache.write_text("x", encoding="utf-8")

            with patch("core.auth.token_cache_dir", return_value=root):
                reset_user_session()

            self.assertTrue(cache.exists())


class InteractiveConnectionTests(unittest.TestCase):
    def test_adomd_connection_uses_msolap_login(self) -> None:
        text = interactive_connection_string(
            "Data Source=powerbi://api.powerbi.com/v1.0/myorg/WS"
        )
        self.assertIn("Interactive Login=Always", text)
        self.assertIn("Identity Mode=Connection", text)
        self.assertNotIn("Password=", text)
        self.assertNotIn("AccessToken", text)

    def test_local_connection_is_unchanged(self) -> None:
        value = "Data Source=localhost:1234"
        self.assertEqual(interactive_connection_string(value), value)

    def test_tom_connection_uses_reuse_login(self) -> None:
        text = build_connection_string(
            "powerbi://api.powerbi.com/v1.0/myorg/WS",
            "Model",
            interactive=True,
        )
        self.assertIn("Interactive Login=Always", text)
        self.assertIn("Identity Mode=Connection", text)
        self.assertNotIn("Password=", text)
        self.assertIn("Initial Catalog=Model", text)
        self.assertNotIn("Provider=MSOLAP", text)


class AuthSettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        reset_user_session()

    def tearDown(self) -> None:
        reset_user_session()

    def test_auth_returns_user_session(self) -> None:
        store = SettingsStore(self.root / "settings.json", registry_reader=lambda: {})
        store.set("auth/tenant_id", "tenant")
        self.assertIs(store.auth(), user_session())
        self.assertEqual(user_session().tenant_id, "tenant")




if __name__ == "__main__":
    unittest.main()
