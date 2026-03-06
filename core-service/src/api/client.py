"""HTTP client for the simulator FastAPI backend."""

from __future__ import annotations

import logging
import os
import sys
import threading
from pathlib import Path
from typing import Any

import requests  # type: ignore[import-untyped]

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from shared.exceptions import (  # noqa: E402
    ExecutionServiceError,
    ExecutionServiceTimeout,
    ExecutionServiceUnavailable,
)

logger = logging.getLogger(__name__)


class AppExecutionClient:
    """Thin client around the app FastAPI endpoints."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        connect_timeout: float = 5.0,
    ) -> None:
        configured_base_url = base_url if base_url is not None else os.getenv("CORE_APP_API_BASE")
        self.base_url = (configured_base_url or "http://127.0.0.1:8000").rstrip("/")
        self.connect_timeout = connect_timeout

    def submit_core_payload(
        self, payload: dict[str, Any], *, timeout: float = 30.0
    ) -> dict[str, Any]:
        return self._request_json("post", "/api/core/execute", json=payload, timeout=timeout)

    def get_status(self, run_id: str, *, timeout: float = 10.0) -> dict[str, Any]:
        return self._request_json("get", f"/api/status/{run_id}", timeout=timeout)

    def get_result(self, run_id: str, *, timeout: float = 10.0) -> dict[str, Any]:
        return self._request_json("get", f"/api/execute/{run_id}/result", timeout=timeout)

    def list_executions(
        self,
        *,
        status: str | None = None,
        offset: int = 0,
        limit: int = 20,
        timeout: float = 10.0,
    ) -> dict[str, Any]:
        params: dict[str, str | int] = {"offset": offset, "limit": limit}
        if status:
            params["status"] = status
        return self._request_json("get", "/api/executions", params=params, timeout=timeout)

    def start_stream(self, run_id: str, *, read_timeout: float = 330.0) -> None:
        """Consume the SSE stream fully so queued runs actually execute."""
        url = f"{self.base_url}/api/execute/{run_id}/stream"
        try:
            with requests.get(
                url,
                stream=True,
                timeout=(self.connect_timeout, read_timeout),
            ) as response:
                self._raise_for_status(response)
                for _line in response.iter_lines(decode_unicode=True):
                    continue
        except requests.Timeout as exc:
            raise ExecutionServiceTimeout(f"execution stream timeout for run {run_id}") from exc
        except requests.ConnectionError as exc:
            raise ExecutionServiceUnavailable(f"execution stream unavailable: {exc}") from exc
        except requests.RequestException as exc:
            raise ExecutionServiceError(f"execution stream failed: {exc}") from exc

    def start_stream_async(self, run_id: str, *, read_timeout: float = 330.0) -> threading.Thread:
        def _runner() -> None:
            try:
                self.start_stream(run_id, read_timeout=read_timeout)
            except Exception as exc:  # pragma: no cover - background logging path
                logger.exception(
                    "core_execution_stream_failed",
                    extra={"run_id": run_id, "error": str(exc)},
                )

        thread = threading.Thread(
            target=_runner,
            name=f"core-exec-stream-{run_id[:8]}",
            daemon=True,
        )
        thread.start()
        return thread

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        timeout: float,
        **kwargs: Any,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        try:
            response = requests.request(
                method,
                url,
                timeout=(self.connect_timeout, timeout),
                **kwargs,
            )
            self._raise_for_status(response)
            data = response.json()
            if not isinstance(data, dict):
                raise ExecutionServiceError(f"unexpected response type from {url}")
            return data
        except requests.Timeout as exc:
            raise ExecutionServiceTimeout(f"request timeout: {url}") from exc
        except requests.ConnectionError as exc:
            raise ExecutionServiceUnavailable(f"request unavailable: {url}") from exc
        except requests.RequestException as exc:
            raise ExecutionServiceError(f"request failed: {url}: {exc}") from exc
        except ValueError as exc:
            raise ExecutionServiceError(f"invalid JSON from {url}: {exc}") from exc

    @staticmethod
    def _raise_for_status(response: requests.Response) -> None:
        if response.ok:
            return

        detail = response.text.strip()
        try:
            payload = response.json()
            if isinstance(payload, dict):
                detail = str(payload.get("detail") or payload.get("error") or detail)
        except ValueError:
            pass

        if response.status_code == 504:
            raise ExecutionServiceTimeout(detail or "execution timeout")
        if response.status_code >= 500:
            raise ExecutionServiceUnavailable(detail or "execution backend unavailable")
        raise ExecutionServiceError(detail or f"execution backend returned {response.status_code}")
