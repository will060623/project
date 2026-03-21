from __future__ import annotations

import sys
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from services.execution_backend.base import ExecutionBackendError  # noqa: E402
from services.execution_backend.execution_service_backend import (  # noqa: E402
    ExecutionServiceBackend,
)


def test_build_execute_payload_preserves_runtime_fields() -> None:
    backend = ExecutionServiceBackend("http://execution-service.local")
    payload, meta = backend._build_execute_payload(
        {
            "playbook_name": "Generated Demo",
            "options": {"timeout": 180, "cleanup": False},
            "variables": {"A": "1"},
            "steps": [
                {
                    "step_id": "step-01",
                    "technique_id": "T1082",
                    "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=uname+-a'",
                    "executor": "bash",
                    "target_hint": "attacker",
                    "expected_output": "Linux",
                    "execution_mode": "docker",
                    "control": {"safety": "harmless"},
                }
            ],
        },
        run_id="run-12345678",
    )

    assert payload["playbook"]["scenario"].startswith("Generated Demo")
    assert payload["playbook"]["scenario"].endswith("[app-run:run-1234]")
    assert payload["playbook"]["tests"][0]["target"] == "attacker"
    assert payload["playbook"]["tests"][0]["execution_mode"] == "docker"
    assert payload["playbook"]["tests"][0]["expected_output"] == "Linux"
    assert payload["options"] == {"timeout": 180, "cleanup": False}
    assert payload["playbook"]["variables"] == {"A": "1"}
    assert meta[0].step_ref == "step-01"
    assert meta[0].safety == "harmless"


def test_run_streaming_emits_successful_step_without_dry_run(monkeypatch) -> None:
    backend = ExecutionServiceBackend("http://execution-service.local")
    monkeypatch.setattr(
        backend,
        "_start_remote_execution",
        lambda **_kwargs: {"mode": "async", "exec_id": "ext-1", "response": {"exec_id": "ext-1"}},
    )
    monkeypatch.setattr(
        backend,
        "_stream_remote_steps",
        lambda **_kwargs: iter(
            [
                {
                    "type": "step_start",
                    "step_ref": "step-01",
                    "technique_id": "T1082",
                    "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=uname+-a'",
                    "executor": "bash",
                    "safety": "harmless",
                    "depends_on": [],
                },
                {
                    "type": "step_result",
                    "step_ref": "step-01",
                    "technique_id": "T1082",
                    "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=uname+-a'",
                    "executor": "bash",
                    "status": "success",
                    "exit_code": None,
                    "stdout": "Linux victim-host 6.8.0",
                    "stderr": "",
                    "safety": "harmless",
                    "duration_ms": 420,
                },
            ]
        ),
    )
    monkeypatch.setattr(
        backend,
        "_await_final_response",
        lambda **_kwargs: {
            "exec_id": "ext-1",
            "status": "success",
            "steps": [
                {
                    "technique": "T1082",
                    "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=uname+-a'",
                    "execution_mode": "docker",
                    "status": "success",
                    "output": "Linux victim-host 6.8.0",
                    "error": "",
                    "duration_seconds": 0.42,
                }
            ],
        },
    )

    events = list(
        backend._run_streaming(
            run_id="run-12345678",
            playbook_ir={
                "playbook_name": "Generated Demo",
                "steps": [
                    {
                        "step_id": "step-01",
                        "technique_id": "T1082",
                        "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=uname+-a'",
                        "executor": "bash",
                        "target_hint": "attacker",
                        "expected_output": "Linux",
                        "execution_mode": "docker",
                        "control": {"safety": "harmless"},
                    }
                ],
            },
        )
    )

    assert events[0]["type"] == "start"
    step_results = [event for event in events if event.get("type") == "step_result"]
    assert len(step_results) == 1
    assert step_results[0]["status"] == "success"
    assert step_results[0]["stdout"].startswith("Linux")
    assert events[-1]["type"] == "done"
    assert events[-1]["summary"] == {
        "total": 1,
        "success": 1,
        "failure": 0,
        "skipped": 0,
        "dry_run": 0,
    }


def test_async_endpoint_missing_falls_back_to_legacy_submit(monkeypatch) -> None:
    backend = ExecutionServiceBackend("http://execution-service.local")
    monkeypatch.setattr(
        backend,
        "_request_json",
        lambda method, path, **_kwargs: (
            (_ for _ in ()).throw(ExecutionBackendError("execution-service HTTP 404: missing"))
            if path == "/api/execute/async"
            else {}
        ),
    )
    monkeypatch.setattr(backend, "_snapshot_execution_ids", lambda: set())
    monkeypatch.setattr(backend, "_wait_for_execution_id", lambda **_kwargs: "legacy-1")

    def fake_submit(_payload, _timeout, state) -> None:
        state.response = {
            "exec_id": "legacy-1",
            "status": "success",
            "steps": [],
        }

    monkeypatch.setattr(backend, "_submit_execute_worker", fake_submit)
    start_state = backend._start_remote_execution(
        payload={"playbook": {"scenario": "Legacy Scenario", "tests": []}, "options": {}},
        scenario_name="Legacy Scenario",
        run_id="run-legacy",
        submit_timeout=60.0,
    )

    assert start_state["mode"] == "legacy"
    assert start_state["exec_id"] == "legacy-1"


def test_run_streaming_prepares_requested_environment_profile(monkeypatch) -> None:
    backend = ExecutionServiceBackend("http://execution-service.local")
    calls: list[tuple[str, str, object | None]] = []

    def fake_request_json(method, path, **kwargs):
        calls.append((method, path, kwargs.get("json_body")))
        if path == "/api/environments/setup":
            return {"status": "ok"}
        if path == "/api/execute/async":
            return {"exec_id": "ext-1"}
        if path == "/api/status/ext-1":
            return {"exec_id": "ext-1", "status": "success", "steps": []}
        raise AssertionError(f"unexpected request path: {path}")

    monkeypatch.setattr(backend, "_request_json", fake_request_json)
    monkeypatch.setattr(backend, "_stream_remote_steps", lambda **_kwargs: iter(()))

    list(
        backend._run_streaming(
            run_id="run-12345678",
            playbook_ir={
                "playbook_name": "Profiled Demo",
                "environment_profile": "docker_defended",
                "metadata": {
                    "web_surface": {
                        "cgi_enabled": False,
                        "ssh_root_login": False,
                        "ssh_password_auth": True,
                    },
                    "binary_protections": {
                        "nx": "on",
                        "stack_canary": "strong",
                        "pie": "on",
                        "relro": "full",
                    },
                },
                "steps": [
                    {
                        "step_id": "step-01",
                        "technique_id": "T1082",
                        "command": "whoami",
                        "executor": "bash",
                    }
                ],
            },
        )
    )

    assert calls[0] == (
        "POST",
        "/api/environments/setup",
        {
            "profile": "docker_defended",
            "web_surface": {
                "cgi_enabled": False,
                "ssh_root_login": False,
                "ssh_password_auth": True,
            },
            "binary_protections": {
                "nx": "on",
                "stack_canary": "strong",
                "pie": "on",
                "relro": "full",
            },
        },
    )
    assert calls[1][1] == "/api/execute/async"


def test_run_streaming_prepares_requested_target_id(monkeypatch) -> None:
    backend = ExecutionServiceBackend("http://execution-service.local")
    calls: list[tuple[str, str, object | None]] = []

    def fake_request_json(method, path, **kwargs):
        calls.append((method, path, kwargs.get("json_body")))
        if path == "/api/environments/setup":
            return {"status": "ok"}
        if path == "/api/execute/async":
            return {"exec_id": "ext-juice-1"}
        if path == "/api/status/ext-juice-1":
            return {"exec_id": "ext-juice-1", "status": "success", "steps": []}
        raise AssertionError(f"unexpected request path: {path}")

    monkeypatch.setattr(backend, "_request_json", fake_request_json)
    monkeypatch.setattr(backend, "_stream_remote_steps", lambda **_kwargs: iter(()))

    list(
        backend._run_streaming(
            run_id="run-juice-1234",
            playbook_ir={
                "playbook_name": "Juice Shop Admin Access",
                "metadata": {
                    "target_id": "juice_shop_admin",
                },
                "steps": [
                    {
                        "step_id": "step-01",
                        "technique_id": "T1595",
                        "command": "curl -fsS http://sim-juice-shop:3000/",
                        "executor": "bash",
                        "target_hint": "attacker",
                    }
                ],
            },
        )
    )

    assert calls[0] == (
        "POST",
        "/api/environments/setup",
        {
            "target_id": "juice_shop_admin",
        },
    )
    assert calls[1][1] == "/api/execute/async"
