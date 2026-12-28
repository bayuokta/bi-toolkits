"""Presenter tab Pengaturan untuk web (tanpa Qt).

Menangani identitas akun 365, preferensi RLS, cakupan ekstraksi, dan tampilan.
Tidak ada path database atau snapshot lagi.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from core.errors import ExtractionError
from core.requests import SCOPES

from .. import settings as keys
from ..auth_state import status as auth_status
from ..settings_store import SettingsStore

THEMES = ("dark", "light")


def _saved_scope(store: SettingsStore, key: str) -> str:
    value = store.get_str(key, "")
    if value not in SCOPES:
        value = store.get_str(keys.SETTINGS_SCOPE_KEY, "both")
    return value if value in SCOPES else "both"


def build_state(store: SettingsStore) -> dict[str, Any]:
    """Nilai formulir Pengaturan, tanpa secret."""
    auth = auth_status(store)
    username, roles = store.rls()
    active_tab = store.get_str(keys.SETTINGS_ACTIVE_TAB_KEY, "local")
    if active_tab not in keys.ACTIVE_TABS:
        active_tab = "local"
    theme = store.get_str(keys.SETTINGS_UI_THEME_KEY, "dark")
    return {
        "auth": auth,
        "rls": {"username": username, "roles": ",".join(roles)},
        "extraction": {
            "scope_local": _saved_scope(store, keys.SETTINGS_SCOPE_LOCAL_KEY),
            "scope_service": _saved_scope(store, keys.SETTINGS_SCOPE_SERVICE_KEY),
            "active_tab": active_tab,
            "out_dir": store.get_str(keys.SETTINGS_OUT_DIR_KEY),
        },
        "ui": {
            "theme": theme if theme in THEMES else "dark",
            "motion": store.get_bool(keys.SETTINGS_UI_MOTION_KEY, True),
            "show_console": store.get_bool(keys.SETTINGS_UI_CONSOLE_KEY, True),
            "check_updates": store.get_bool(keys.SETTINGS_UI_UPDATE_KEY, True),
        },
        "meta": store.describe(),
    }


# -- penyimpanan ---------------------------------------------------------
def save_rls(store: SettingsStore, username: str, roles: Any) -> dict[str, Any]:
    store.set_rls(username, roles if roles is not None else "")
    return build_state(store)


def save_ui(
    store: SettingsStore,
    theme: str | None = None,
    motion: bool | None = None,
    show_console: bool | None = None,
    check_updates: bool | None = None,
) -> dict[str, Any]:
    changes: dict[str, Any] = {}
    if theme is not None:
        value = str(theme).strip()
        if value not in THEMES:
            raise ExtractionError(f"Unknown theme: {theme}")
        changes[keys.SETTINGS_UI_THEME_KEY] = value
    if motion is not None:
        changes[keys.SETTINGS_UI_MOTION_KEY] = bool(motion)
    if show_console is not None:
        changes[keys.SETTINGS_UI_CONSOLE_KEY] = bool(show_console)
    if check_updates is not None:
        changes[keys.SETTINGS_UI_UPDATE_KEY] = bool(check_updates)
    if changes:
        store.update(changes)
    return build_state(store)


def save_extraction(
    store: SettingsStore,
    *,
    scope_local: str | None = None,
    scope_service: str | None = None,
    active_tab: str | None = None,
    out_dir: str | None = None,
) -> dict[str, Any]:
    changes: dict[str, Any] = {}
    for name, value, key in (
        ("scope local", scope_local, keys.SETTINGS_SCOPE_LOCAL_KEY),
        ("scope service", scope_service, keys.SETTINGS_SCOPE_SERVICE_KEY),
    ):
        if value is None:
            continue
        text = str(value).strip()
        if text not in SCOPES:
            raise ExtractionError(f"Unknown {name} scope: {value}")
        changes[key] = text
    if active_tab is not None:
        text = str(active_tab).strip()
        if text not in keys.ACTIVE_TABS:
            raise ExtractionError(f"Unknown sub-tab: {active_tab}")
        changes[keys.SETTINGS_ACTIVE_TAB_KEY] = text
    if out_dir is not None:
        text = str(out_dir).strip().strip('"')
        if text:
            path = Path(text).expanduser()
            if not path.is_absolute():
                raise ExtractionError("Output folder must be absolute.")
            text = str(path)
        changes[keys.SETTINGS_OUT_DIR_KEY] = text
    if changes:
        store.update(changes)
    return build_state(store)
