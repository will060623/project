"""Dashboard <-> Execution Service API client."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, cast

import requests  # type: ignore[import-untyped]


@dataclass
class ApiClientError(Exception):
    """API 호출 실패를 래핑한다."""

    message: str
    status_code: int | None = None
    payload: Any | None = None

    def __str__(self) -> str:
        return self.message


class ExecutionApiClient:
    """Execution Service API 클라이언트."""

    def __init__(self, base_url: str, timeout: float = 10.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    @staticmethod
    def _is_json_content_type(content_type: str) -> bool:
        normalized = content_type.lower()
        return "application/json" in normalized or "+json" in normalized

    @staticmethod
    def _payload_preview(payload: Any) -> str:
        if payload is None:
            return ""
        text = str(payload).strip().replace("\n", " ")
        return text[:160]

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        kwargs.setdefault("timeout", self.timeout)
        try:
            response = self.session.request(method, self._url(path), **kwargs)
        except requests.RequestException as exc:
            raise ApiClientError(f"Execution API 연결 실패: {exc}") from exc

        if response.status_code >= 400:
            payload: Any
            try:
                payload = response.json()
            except ValueError:
                payload = response.text
            message = payload.get("detail") if isinstance(payload, dict) else str(payload)
            raise ApiClientError(
                message=message or "Execution API 요청 실패",
                status_code=response.status_code,
                payload=payload,
            )

        if not response.content:
            return {}
        content_type = response.headers.get("content-type", "")
        if not self._is_json_content_type(content_type):
            raise ApiClientError(
                message=(
                    "Execution API returned non-JSON response "
                    f"(status={response.status_code}, content_type={content_type or 'unknown'}): "
                    f"{self._payload_preview(response.text)}"
                ),
                status_code=response.status_code,
                payload=response.text,
            )
        try:
            return response.json()
        except ValueError as exc:
            raise ApiClientError(
                message=(
                    "Execution API returned invalid JSON "
                    f"(status={response.status_code}, content_type={content_type or 'unknown'})"
                ),
                status_code=response.status_code,
                payload=response.text,
            ) from exc

    def health(self) -> dict[str, Any]:
        return cast(dict[str, Any], self._request("GET", "/health"))

    def list_executions(
        self,
        *,
        status: str | None = None,
        offset: int = 0,
        limit: int = 20,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"offset": offset, "limit": limit}
        if status:
            params["status"] = status
        return cast(dict[str, Any], self._request("GET", "/api/executions", params=params))

    def get_execution(self, exec_id: str) -> dict[str, Any]:
        return cast(dict[str, Any], self._request("GET", f"/api/status/{exec_id}"))

    def get_logs(self, exec_id: str) -> dict[str, Any]:
        """실행 로그를 조회한다 (히트맵 집계용)."""
        return cast(dict[str, Any], self._request("GET", f"/api/logs/{exec_id}"))

    def list_playbooks(self) -> dict[str, Any]:
        return cast(dict[str, Any], self._request("GET", "/api/playbooks"))

    def execute_playbook(
        self,
        filename: str,
        *,
        timeout: int = 300,
        cleanup: bool = True,
    ) -> dict[str, Any]:
        payload = {"options": {"timeout": timeout, "cleanup": cleanup}}
        return cast(
            dict[str, Any],
            self._request(
                "POST",
                f"/api/playbooks/{filename}/execute",
                json=payload,
                timeout=max(float(timeout) + 15.0, self.timeout),
            ),
        )

    def execute_playbook_async(
        self,
        filename: str,
        *,
        timeout: int = 300,
        cleanup: bool = True,
    ) -> dict[str, Any]:
        payload = {"options": {"timeout": timeout, "cleanup": cleanup}}
        return cast(
            dict[str, Any],
            self._request(
                "POST",
                f"/api/playbooks/{filename}/execute/async",
                json=payload,
            ),
        )

    def stream_logs(self, exec_id: str) -> requests.Response:
        try:
            response = self.session.get(
                self._url(f"/api/logs/{exec_id}/stream"),
                timeout=(5, None),
                stream=True,
            )
        except requests.RequestException as exc:
            raise ApiClientError(f"SSE 연결 실패: {exc}") from exc

        if response.status_code >= 400:
            raise ApiClientError(
                message=f"SSE 연결 실패 (status={response.status_code})",
                status_code=response.status_code,
                payload=response.text,
            )
        return response

    def cancel_execution(self, exec_id: str) -> dict[str, Any]:
        """실행 취소 요청을 보낸다."""
        return cast(dict[str, Any], self._request("DELETE", f"/api/executions/{exec_id}"))
