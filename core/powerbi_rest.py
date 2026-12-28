"""Client Power BI REST API (endpoint member, tanpa Admin API).

Hanya endpoint yang dapat dipakai akun Microsoft 365 atau service principal
yang menjadi anggota workspace: daftar workspace, dataset per workspace, dan
report per workspace. Semua HTTP lewat :mod:`core.api.transport`.
"""

from __future__ import annotations

import time
from typing import Any, Callable

from .api import ApiError, Transport
from .auth import EntraTokens, POWERBI_SCOPE
from .errors import ExtractionError

API = "https://api.powerbi.com/v1.0/myorg"
MAX_RETRIES = 8
DEFAULT_PAGE_LIMIT = 200

Log = Callable[[str], None]


def _silent(message: str) -> None:
    """Log default: tidak menampilkan apa pun."""


class PowerBIClient:
    """Client endpoint member Power BI REST untuk satu identitas."""

    def __init__(
        self,
        principal: Any,
        *,
        session: Any | None = None,
        msal_app: Any | None = None,
        log: Log = _silent,
        sleep: Callable[[float], None] = time.sleep,
        timeout: int = 120,
    ) -> None:
        principal.validate()
        self.settings = principal
        self._log = log
        self._tokens = EntraTokens(principal, msal_app=msal_app)
        self._transport = Transport(
            self._tokens.provider(POWERBI_SCOPE),
            API,
            session=session,
            sleep=sleep,
            max_retries=MAX_RETRIES,
            timeout=timeout,
            retry_status=(429,),
            log=log,
        )

    # -- lifecycle ---------------------------------------------------------
    def close(self) -> None:
        self._transport.close()

    def __enter__(self) -> "PowerBIClient":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # -- HTTP --------------------------------------------------------------
    def _call(self, method: str, path: str, **kwargs: Any) -> Any:
        if str(method or "").strip().upper() == "DELETE":
            raise ExtractionError(
                "The HTTP DELETE method is forbidden in this tool. Use POST "
                "(e.g. .../clear or .../cancel)."
            )
        return self._transport.json(method, path, **kwargs)

    def _pages(self, path: str, *, limit: int = DEFAULT_PAGE_LIMIT) -> list[dict[str, Any]]:
        """Ambil semua item list sambil mengikuti ``@odata.nextLink``."""
        rows: list[dict[str, Any]] = []
        for item in self._transport.pages(path, limit=limit):
            if isinstance(item, dict):
                rows.append(item)
        return rows

    def _list(self, path: str) -> list[dict[str, Any]]:
        """Ambil satu daftar; kegagalan HTTP diteruskan ke pemanggil."""
        data = self._call("GET", path)
        if isinstance(data, dict):
            data = data.get("value")
        if not isinstance(data, list):
            return []
        return [item for item in data if isinstance(item, dict)]

    # -- member endpoints --------------------------------------------------
    def workspaces(self) -> list[dict[str, Any]]:
        """Daftar workspace yang dapat diakses identitas ini."""
        return self._pages("groups")

    def member_workspaces(self) -> list[tuple[str, str]]:
        return [
            (str(group["id"]), str(group.get("name") or ""))
            for group in self.workspaces()
            if group.get("id")
        ]

    def datasets_in_group(self, workspace_id: str) -> list[dict[str, Any]]:
        """Semantic model di satu workspace."""
        return self._list(f"groups/{workspace_id}/datasets")

    def reports_in_group(self, workspace_id: str) -> list[dict[str, Any]]:
        """Report di satu workspace."""
        return self._list(f"groups/{workspace_id}/reports")

    def dashboards_in_group(self, workspace_id: str) -> list[dict[str, Any]]:
        """Dashboard di satu workspace."""
        return self._list(f"groups/{workspace_id}/dashboards")

    def dataflows_in_group(self, workspace_id: str) -> list[dict[str, Any]]:
        """Dataflow di satu workspace."""
        return self._list(f"groups/{workspace_id}/dataflows")

    def dataset_datasources(
        self, workspace_id: str, dataset_id: str
    ) -> list[dict[str, Any]]:
        """Datasource yang dipakai semantic model di satu workspace."""
        return self._list(
            f"groups/{workspace_id}/datasets/{dataset_id}/datasources"
        )

    def dataflow_datasources(
        self, workspace_id: str, dataflow_id: str
    ) -> list[dict[str, Any]]:
        """Datasource yang dipakai dataflow di satu workspace."""
        return self._list(
            f"groups/{workspace_id}/dataflows/{dataflow_id}/datasources"
        )


__all__ = ["ApiError", "PowerBIClient"]
