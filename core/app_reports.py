"""Deteksi report backing Power BI App dari item Fabric/REST.

Dipakai bersama oleh Lineage dan Analisa: Fabric ``relations`` kadang
mengembalikan backing report dengan ``displayName`` yang sama seperti report
sumber, tanpa prefix ``[App]``. Penanda eksplisit (flag App/prefix) dipakai
lebih dulu; bila tidak ada, pemanggil dapat mencocokkan daftar report member
REST workspace untuk menemukan nama ``[App] ...`` atau ID yang tidak muncul.
"""

from __future__ import annotations

from typing import Any, Mapping

APP_REPORT_PREFIX = "[app]"

APP_ZERO_WIDTH = {0x200B: None, 0x200C: None, 0x200D: None, 0xFEFF: None}

APP_FLAG_FIELDS = (
    "isApp",
    "is_app",
    "isFromApp",
    "appId",
    "appID",
    "app_id",
    "pbiAppId",
    "publishedAppId",
)


def is_app_name(value: Any) -> bool:
    """True bila nama report berawalan ``[App]`` (zero-width diabaikan)."""
    name = str(value or "").translate(APP_ZERO_WIDTH).strip().casefold()
    return name.startswith(APP_REPORT_PREFIX)


def looks_like_app(item: Mapping[str, Any] | None) -> bool:
    """True bila item Fabric/REST membawa penanda backing Power BI App."""
    if not isinstance(item, Mapping):
        return False
    for field in APP_FLAG_FIELDS:
        value = item.get(field)
        if isinstance(value, bool) and value:
            return True
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value:
            return True
        if (
            isinstance(value, str)
            and value.strip()
            and value.strip().lower() not in ("false", "0", "none", "no")
        ):
            return True
    for field in ("displayName", "name", "title"):
        if is_app_name(item.get(field)):
            return True
    return False


__all__ = [
    "APP_FLAG_FIELDS",
    "APP_REPORT_PREFIX",
    "APP_ZERO_WIDTH",
    "is_app_name",
    "looks_like_app",
]
