from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

e2e_test = importlib.import_module("scripts.e2e_test")


def test_build_smoke_request_contains_deterministic_steps() -> None:
    payload = e2e_test.build_smoke_request()

    assert payload["playbook"]["scenario"] == "E2E Smoke - Lab Recon"
    techniques = [step["technique"] for step in payload["playbook"]["tests"]]
    assert techniques == ["T1049", "T1033", "T1083"]
    assert payload["options"]["cleanup"] is False
    assert payload["variables"]["VICTIM_IP"] == "10.10.0.3"


def test_iter_sse_messages_parses_multiple_events() -> None:
    events = e2e_test.iter_sse_messages(
        [
            "event: status\n",
            "data: running\n",
            "\n",
            "event: step\n",
            'data: {"technique":"T1049"}\n',
            "\n",
            "event: done\n",
            "data: completed\n",
            "\n",
        ]
    )

    assert [(event.event, event.data) for event in events] == [
        ("status", "running"),
        ("step", '{"technique":"T1049"}'),
        ("done", "completed"),
    ]


def test_collect_stream_events_waits_for_done_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class DummyResponse:
        def __init__(self, lines: list[bytes]) -> None:
            self._lines = iter(lines)

        def __enter__(self) -> DummyResponse:
            return self

        def __exit__(self, exc_type, exc, tb) -> bool:
            return False

        def readline(self) -> bytes:
            return next(self._lines, b"")

    def fake_open(url: str, **kwargs):  # noqa: ARG001
        return DummyResponse(
            [
                b"event: status\n",
                b"data: running\n",
                b"\n",
                b"event: step\n",
                b'data: {"technique":"T1049"}\n',
                b"\n",
                b"event: step\n",
                b'data: {"technique":"T1033"}\n',
                b"\n",
                b"event: step\n",
                b'data: {"technique":"T1083"}\n',
                b"\n",
                b"event: done\n",
                b"data: success\n",
                b"\n",
            ]
        )

    monkeypatch.setattr(e2e_test, "_open", fake_open)

    events = e2e_test.collect_stream_events(
        "http://127.0.0.1:8080/events/demo",
        timeout_seconds=5.0,
    )

    assert events[-1] == e2e_test.SseEvent("done", "success")


def test_assert_stream_contract_accepts_status_step_done() -> None:
    e2e_test.assert_stream_contract(
        [
            e2e_test.SseEvent("status", "running"),
            e2e_test.SseEvent("step", '{"technique":"T1049"}'),
            e2e_test.SseEvent("step", '{"technique":"T1033"}'),
            e2e_test.SseEvent("step", '{"technique":"T1083"}'),
            e2e_test.SseEvent("done", "completed"),
        ]
    )


def test_assert_stream_contract_rejects_timeout() -> None:
    with pytest.raises(e2e_test.E2EError, match="error events"):
        e2e_test.assert_stream_contract(
            [
                e2e_test.SseEvent("status", "running"),
                e2e_test.SseEvent("timeout", "stream timeout"),
                e2e_test.SseEvent("done", "completed"),
            ]
        )


def test_assert_execution_result_rejects_dry_run() -> None:
    with pytest.raises(e2e_test.E2EError, match="Dry-run"):
        e2e_test.assert_execution_result(
            {
                "status": "completed",
                "steps": [
                    {"status": "dry_run"},
                    {"status": "success"},
                    {"status": "success"},
                ],
            }
        )


def test_assert_execution_result_rejects_non_success() -> None:
    with pytest.raises(e2e_test.E2EError, match="non-success"):
        e2e_test.assert_execution_result(
            {
                "status": "failed",
                "steps": [
                    {"status": "failed"},
                    {"status": "failed"},
                    {"status": "failed"},
                ],
            }
        )


def test_discover_execution_base_uses_first_healthy_candidate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_fetch_json(url: str, *, method: str = "GET", payload=None, timeout: float = 10.0):
        if url == "http://127.0.0.1:5002/health":
            raise e2e_test.E2EError("down")
        if url == "http://127.0.0.1:5001/health":
            return {"status": "ok", "service": "execution-service"}
        raise AssertionError(url)

    monkeypatch.setattr(e2e_test, "fetch_json", fake_fetch_json)

    discovered = e2e_test.discover_execution_base(None, timeout=5.0)

    assert discovered == "http://127.0.0.1:5001"


def test_discover_dashboard_base_prefers_ops_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_fetch_text(url: str, *, timeout: float = 10.0) -> str:
        if url == "http://127.0.0.1:8080/ops/executions":
            return "<html><h1>실행 이력</h1><th>exec_id</th></html>"
        raise AssertionError(url)

    monkeypatch.setattr(e2e_test, "fetch_text", fake_fetch_text)

    discovered = e2e_test.discover_dashboard_base(None, timeout=5.0)

    assert discovered == "http://127.0.0.1:8080/ops"


def test_discover_dashboard_base_accepts_explicit_ops_base(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_fetch_text(url: str, *, timeout: float = 10.0) -> str:
        if url == "http://127.0.0.1:8080/ops/executions":
            return "<html><h1>실행 이력</h1><th>exec_id</th></html>"
        raise AssertionError(url)

    monkeypatch.setattr(e2e_test, "fetch_text", fake_fetch_text)

    discovered = e2e_test.discover_dashboard_base("http://127.0.0.1:8080/ops", timeout=5.0)

    assert discovered == "http://127.0.0.1:8080/ops"


def test_assert_execution_result_rejects_failed_step() -> None:
    with pytest.raises(e2e_test.E2EError, match="all steps"):
        e2e_test.assert_execution_result(
            {
                "status": "completed",
                "steps": [
                    {"status": "success"},
                    {"status": "failed"},
                    {"status": "success"},
                ],
            }
        )
