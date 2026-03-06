from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

APP_ROOT = Path(__file__).resolve().parents[1]
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from core_contract import (  # noqa: E402
    CoreExecuteRequest,
    CoreScenarioRequest,
    to_internal_playbook,
    to_pipeline_scenario,
)
from main import app  # noqa: E402


def test_core_request_legacy_shape_is_normalized() -> None:
    req = CoreExecuteRequest.model_validate(
        {
            "scenario_name": "legacy-scenario",
            "steps": [
                {
                    "technique": "T1059.004 - Unix Shell",
                    "command": "echo hi",
                }
            ],
            "timeout": 120,
            "cleanup": False,
            "execution_mode": "docker_only",
        }
    )

    assert req.scenario == "legacy-scenario"
    assert req.options.timeout == 120
    assert req.options.cleanup is False
    assert req.tests[0].execution_mode == "docker"
    assert req.tests[0].step_id == "step-01"


def test_core_request_playbook_wrapped_shape_is_normalized() -> None:
    req = CoreExecuteRequest.model_validate(
        {
            "playbook": {
                "scenario": "wrapped-scenario",
                "description": "from core",
                "tests": [
                    {
                        "technique": "T1005",
                        "command": "ls /tmp",
                        "depends_on": ["step-00", " ", ""],
                    }
                ],
                "variables": {"A": "1"},
            },
            "variables": {"B": "2"},
        }
    )

    assert req.scenario == "wrapped-scenario"
    assert req.description == "from core"
    assert req.variables == {"A": "1", "B": "2"}
    assert req.tests[0].depends_on == ["step-00"]


def test_to_internal_playbook_preserves_controls_and_dependencies() -> None:
    req = CoreExecuteRequest.model_validate(
        {
            "scenario": "control-check",
            "tests": [
                {
                    "technique": "T1005",
                    "command": "echo ok",
                    "expected_output": "ok",
                    "cleanup": "echo cleanup",
                    "timeout": 77,
                    "on_fail": "stop",
                    "safety": "harmless",
                    "depends_on": ["step-00"],
                }
            ],
        }
    )

    converted = to_internal_playbook(req)
    step = converted.playbook_ir["steps"][0]

    assert step["technique_id"] == "T1005"
    assert step["cleanup_command"] == "echo cleanup"
    assert step["expected_output"] == "ok"
    assert step["depends_on"] == ["step-00"]
    assert step["control"]["on_fail"] == "stop"
    assert step["control"]["safety"] == "harmless"
    assert step["control"]["timeout_sec"] == 77


def test_core_scenario_request_preserves_dsl_fields() -> None:
    req = CoreScenarioRequest.model_validate(
        {
            "name": "dsl-scenario",
            "steps": [
                {
                    "ttp": "T1190",
                    "description": "entry",
                    "command": "echo ingress",
                    "target": "attacker",
                    "expected_output": "ingress",
                    "execution_mode": "docker_only",
                    "depends_on": [" ", "step-00"],
                    "timeout": 45,
                    "safety": "harmless",
                    "on_fail": "stop",
                }
            ],
        }
    )

    scenario_json = to_pipeline_scenario(req)
    step = scenario_json["steps"][0]

    assert req.scenario_name == "dsl-scenario"
    assert step["technique"] == "T1190"
    assert step["target"] == "attacker"
    assert step["expected_output"] == "ingress"
    assert step["depends_on"] == ["step-00"]
    assert step["parameters"]["command"] == "echo ingress"
    assert step["parameters"]["execution_mode"] == "docker"
    assert step["control"]["timeout_sec"] == 45
    assert step["control"]["safety"] == "harmless"
    assert step["control"]["on_fail"] == "stop"


def test_validation_error_shape_is_standardized() -> None:
    client = TestClient(app)
    # required field scenario_id 누락
    response = client.post("/api/execute", json={})

    assert response.status_code == 422
    payload = response.json()
    assert payload["error"] == "validation_error"
    assert isinstance(payload["details"], list)
    assert payload["details"][0]["field"]
    assert payload["details"][0]["message"]
    assert payload["details"][0]["type"]


def test_core_execute_endpoint_ingests_and_returns_run(monkeypatch) -> None:
    class DummyBackend:
        name = "local"

    monkeypatch.setattr("routes.core.db.save_scenario", lambda *_args, **_kwargs: "scn-core-1")
    monkeypatch.setattr(
        "routes.core.db.get_scenario",
        lambda _scenario_id: {"id": "scn-core-1", "playbook_id": 321},
    )
    monkeypatch.setattr("routes.core.db.create_run", lambda *_args, **_kwargs: "run-core-1")
    monkeypatch.setattr("routes.core.get_execution_backend", lambda: DummyBackend())

    client = TestClient(app)
    response = client.post(
        "/api/core/execute",
        json={
            "scenario_name": "core-route-test",
            "steps": [{"technique": "T1005", "command": "echo hi"}],
            "timeout": 100,
            "cleanup": True,
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["scenario_id"] == "scn-core-1"
    assert payload["run_id"] == "run-core-1"
    assert payload["status"] == "pending"
    assert payload["backend"] == "local"
    assert payload["source"] == "core_adapter_v1"


def test_core_execute_endpoint_accepts_scenario_payload(monkeypatch) -> None:
    class DummyBackend:
        name = "local"

    captured = {}

    def _fake_save_scenario(scenario_json, dsl_yaml, playbook_ir):
        captured["scenario_json"] = scenario_json
        captured["dsl_yaml"] = dsl_yaml
        captured["playbook_ir"] = playbook_ir
        return "scn-core-dsl-1"

    monkeypatch.setattr(
        "routes.core.run_pipeline",
        lambda scenario_json, platform="linux": (
            {"attack_chain": []},
            "dsl-version: scenario-dsl/1.1\n",
            {"steps": [{"step_id": "step-01", "command": "echo hi"}]},
        ),
    )
    monkeypatch.setattr("routes.core.db.save_scenario", _fake_save_scenario)
    monkeypatch.setattr(
        "routes.core.db.get_scenario",
        lambda _scenario_id: {"id": "scn-core-dsl-1", "playbook_id": 111},
    )
    monkeypatch.setattr("routes.core.db.create_run", lambda *_args, **_kwargs: "run-core-dsl-1")
    monkeypatch.setattr("routes.core.get_execution_backend", lambda: DummyBackend())

    client = TestClient(app)
    response = client.post(
        "/api/core/execute",
        json={
            "scenario": {
                "scenario_name": "dsl-route-test",
                "description": "from scenario",
                "steps": [
                    {
                        "technique": "T1083 - File and Directory Discovery",
                        "description": "list files",
                        "command": "find /tmp -maxdepth 1 -type f",
                        "target": "victim",
                        "expected_output": "tmp",
                    }
                ],
            },
            "timeout": 55,
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["scenario_id"] == "scn-core-dsl-1"
    assert payload["run_id"] == "run-core-dsl-1"
    assert payload["source"] == "core_dsl_v1"
    assert (
        captured["scenario_json"]["steps"][0]["parameters"]["command"]
        == "find /tmp -maxdepth 1 -type f"
    )
    assert captured["scenario_json"]["steps"][0]["expected_output"] == "tmp"
