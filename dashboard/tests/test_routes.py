from __future__ import annotations

from typing import Literal
from unittest.mock import MagicMock

from api_client import ApiClientError


class DummyStreamResponse:
    def __init__(self, lines: list[str]) -> None:
        self._lines = lines

    def __enter__(self) -> DummyStreamResponse:
        return self

    def __exit__(self, exc_type, exc, tb) -> Literal[False]:
        return False

    def iter_lines(self, decode_unicode: bool = True):  # noqa: ARG002
        yield from self._lines


def _seed_default_api(mock_api: MagicMock) -> None:
    mock_api.health.return_value = {
        "status": "ok",
        "service": "execution-service",
        "timestamp": "2026-03-04T00:00:00Z",
    }
    mock_api.list_executions.return_value = {
        "items": [],
        "total": 0,
        "offset": 0,
        "limit": 20,
        "has_more": False,
    }
    mock_api.list_playbooks.return_value = {
        "playbooks": [],
        "total": 0,
    }
    mock_api.get_execution.return_value = {
        "exec_id": "abc12345",
        "scenario": "demo",
        "status": "running",
        "started_at": "2026-03-04T00:00:00Z",
        "finished_at": None,
        "total_duration_seconds": 0.1,
        "steps": [],
    }
    mock_api.stream_logs.return_value = DummyStreamResponse([])
    mock_api.get_logs.return_value = {"steps": []}
    mock_api.cancel_execution.return_value = {
        "exec_id": "abc12345",
        "status": "cancelling",
    }


def test_index_success(client, mock_api: MagicMock) -> None:
    _seed_default_api(mock_api)
    mock_api.list_executions.return_value = {
        "items": [
            {
                "exec_id": "run-001",
                "scenario": "web test",
                "status": "success",
                "started_at": "2026-03-04T00:00:00Z",
                "step_count": 1,
            }
        ],
        "total": 1,
        "offset": 0,
        "limit": 5,
        "has_more": False,
    }

    response = client.get("/")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "run-001" in html
    assert "execution-service" in html


def test_index_respects_forwarded_prefix(client, mock_api: MagicMock) -> None:
    _seed_default_api(mock_api)

    response = client.get("/", headers={"X-Forwarded-Prefix": "/ops"})
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'href="/ops/executions"' in html
    assert 'href="/ops/static/css/app.css"' in html


def test_index_service_down(client, mock_api: MagicMock) -> None:
    _seed_default_api(mock_api)
    mock_api.health.side_effect = ApiClientError("connection refused")

    response = client.get("/")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "connection refused" in html


def test_executions_filter(client, mock_api: MagicMock) -> None:
    _seed_default_api(mock_api)
    mock_api.list_executions.return_value = {
        "items": [
            {
                "exec_id": "run-fail",
                "scenario": "failing case",
                "status": "failed",
                "started_at": "2026-03-04T00:00:00Z",
                "step_count": 2,
            }
        ],
        "total": 1,
        "offset": 0,
        "limit": 20,
        "has_more": False,
    }

    response = client.get("/executions?status=failed")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "run-fail" in html
    mock_api.list_executions.assert_called_once_with(status="failed", offset=0, limit=20)


def test_execution_detail_shows_cancel_for_running(client, mock_api: MagicMock) -> None:
    _seed_default_api(mock_api)
    response = client.get("/executions/abc12345")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "취소" in html
    assert "/executions/abc12345/cancel" in html


def test_execution_detail_hides_cancel_for_success(client, mock_api: MagicMock) -> None:
    _seed_default_api(mock_api)
    mock_api.get_execution.return_value = {
        "exec_id": "done1234",
        "scenario": "done",
        "status": "success",
        "started_at": "2026-03-04T00:00:00Z",
        "finished_at": "2026-03-04T00:00:01Z",
        "total_duration_seconds": 1.0,
        "steps": [],
    }

    response = client.get("/executions/done1234")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "/executions/done1234/cancel" not in html


def test_cancel_execution_redirect(client, mock_api: MagicMock) -> None:
    _seed_default_api(mock_api)
    response = client.post("/executions/abc12345/cancel", follow_redirects=False)

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/executions/abc12345")
    mock_api.cancel_execution.assert_called_once_with("abc12345")


def test_playbooks_execute_redirect(client, mock_api: MagicMock) -> None:
    _seed_default_api(mock_api)
    mock_api.execute_playbook_async.return_value = {"exec_id": "new-1234"}

    response = client.post(
        "/playbooks/execute",
        data={"filename": "recon.yaml", "timeout": "300", "cleanup": "true"},
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/executions/new-1234")
    mock_api.execute_playbook_async.assert_called_once_with(
        "recon.yaml",
        timeout=300,
        cleanup=True,
    )


def test_events_proxy_stream(client, mock_api: MagicMock) -> None:
    _seed_default_api(mock_api)
    mock_api.stream_logs.return_value = DummyStreamResponse(
        [
            "event: status",
            "data: running",
            "",
            "event: done",
            "data: success",
            "",
        ]
    )

    response = client.get("/events/abc12345")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert response.mimetype == "text/event-stream"
    assert "event: status" in body
    assert "event: done" in body


def test_execution_detail_uses_prefixed_events_url(client, mock_api: MagicMock) -> None:
    _seed_default_api(mock_api)

    response = client.get("/executions/abc12345", headers={"X-Forwarded-Prefix": "/ops"})
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'window.__EVENTS_URL__ = "/ops/events/abc12345";' in html


def test_heatmap_success(client, mock_api: MagicMock) -> None:
    _seed_default_api(mock_api)
    mock_api.list_executions.return_value = {
        "items": [
            {"exec_id": "run-1"},
            {"exec_id": "run-2"},
        ],
        "total": 2,
        "offset": 0,
        "limit": 200,
        "has_more": False,
    }
    mock_api.get_logs.side_effect = [
        {
            "steps": [
                {"technique": "T1059.001", "status": "success"},
                {"technique": "T1110", "status": "failed"},
            ]
        },
        {
            "steps": [
                {"technique": "T1059.001", "status": "running"},
                {"technique": "T1014", "status": "blocked"},
            ]
        },
    ]

    response = client.get("/heatmap")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "T1059.001" in html
    assert "Execution" in html
    assert "T1014" in html
    assert "Persistence" in html
    assert "blocked" in html


def test_heatmap_failure_status_dominates_success(client, mock_api: MagicMock) -> None:
    _seed_default_api(mock_api)
    mock_api.list_executions.return_value = {
        "items": [{"exec_id": "run-1"}, {"exec_id": "run-2"}],
        "total": 2,
        "offset": 0,
        "limit": 200,
        "has_more": False,
    }
    mock_api.get_logs.side_effect = [
        {"steps": [{"technique": "T1059.001", "status": "success"}]},
        {"steps": [{"technique": "T1059.001", "status": "failed"}]},
    ]

    response = client.get("/heatmap")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "T1059.001" in html
    assert "badge failed" in html
    assert "badge success" not in html


def test_404_page(client, mock_api: MagicMock) -> None:
    _seed_default_api(mock_api)
    response = client.get("/route-does-not-exist")
    html = response.get_data(as_text=True)

    assert response.status_code == 404
    assert "404" in html


def test_500_page(client, mock_api: MagicMock) -> None:
    _seed_default_api(mock_api)
    response = client.get("/_boom-for-test")
    html = response.get_data(as_text=True)

    assert response.status_code == 500
    assert "내부 서버 오류" in html
