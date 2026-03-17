from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

APP_ROOT = Path(__file__).resolve().parents[1]
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from main import app  # noqa: E402


def test_health_includes_dashboard_fields() -> None:
    client = TestClient(app)
    resp = client.get("/health")
    body = resp.json()
    assert resp.status_code == 200
    assert body["status"] == "ok"
    assert body["service"] == "app-fastapi"
    assert body["timestamp"]


def test_root_dashboard_includes_environment_controls() -> None:
    client = TestClient(app)
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.text
    assert 'id="environment-profile"' in html
    assert 'id="preview-environment-card"' in html
    assert 'id="prot-stack-canary"' in html


def test_list_executions_dashboard_shape(monkeypatch) -> None:
    monkeypatch.setattr(
        "routes.execution.db.list_runs_page",
        lambda **_kwargs: (
            [
                {
                    "id": "run-1",
                    "scenario_name": "demo",
                    "status": "completed",
                    "started_at": None,
                    "finished_at": None,
                    "step_count": 2,
                }
            ],
            1,
        ),
    )
    client = TestClient(app)
    resp = client.get("/api/executions?offset=0&limit=20")
    body = resp.json()
    assert resp.status_code == 200
    assert body["total"] == 1
    assert body["has_more"] is False
    assert body["items"][0]["exec_id"] == "run-1"
    assert body["items"][0]["status"] == "success"
    assert body["items"][0]["step_count"] == 2


def test_status_endpoint_maps_run_and_steps(monkeypatch) -> None:
    monkeypatch.setattr(
        "routes.execution.db.get_run",
        lambda _run_id: {
            "id": "run-2",
            "scenario_id": "scn-2",
            "status": "completed",
            "started_at": None,
            "finished_at": None,
            "step_results": [
                {
                    "technique_id": "T1005",
                    "command": "echo hi",
                    "status": "success",
                    "stdout": "hi",
                    "stderr": "",
                    "executor": "bash",
                }
            ],
        },
    )
    monkeypatch.setattr(
        "routes.execution.db.get_scenario", lambda _scenario_id: {"name": "demo-scn"}
    )

    client = TestClient(app)
    resp = client.get("/api/status/run-2")
    body = resp.json()
    assert resp.status_code == 200
    assert body["exec_id"] == "run-2"
    assert body["scenario"] == "demo-scn"
    assert body["status"] == "success"
    assert body["steps"][0]["technique"] == "T1005"
    assert body["steps"][0]["status"] == "success"


def test_cancel_execution_endpoint(monkeypatch) -> None:
    monkeypatch.setattr(
        "routes.execution.db.get_run", lambda _run_id: {"id": "run-3", "status": "running"}
    )
    monkeypatch.setattr("routes.execution.db.cancel_run", lambda _run_id: True)

    client = TestClient(app)
    resp = client.delete("/api/executions/run-3")
    body = resp.json()
    assert resp.status_code == 200
    assert body["exec_id"] == "run-3"
    assert body["status"] == "cancelled"


def test_playbook_list_and_execute_endpoints(monkeypatch) -> None:
    monkeypatch.setattr(
        "routes.execution.db.list_playbooks",
        lambda limit=200: [
            {"id": 11, "scenario_name": "db-scenario", "scenario_id": "scn-11", "step_count": 3}
        ],
    )
    monkeypatch.setattr(
        "routes.execution.db.get_playbook_meta",
        lambda _playbook_id: {"id": 11, "scenario_id": "scn-11", "scenario_name": "db-scenario"},
    )
    monkeypatch.setattr("routes.execution.db.create_run", lambda *_args, **_kwargs: "run-11")

    class DummyBackend:
        name = "local"

    monkeypatch.setattr(
        "routes.execution.get_execution_backend", lambda *_args, **_kwargs: DummyBackend()
    )

    client = TestClient(app)
    list_resp = client.get("/api/playbooks")
    list_body = list_resp.json()
    assert list_resp.status_code == 200
    assert list_body["playbooks"][0]["filename"] == "db-playbook-11.yaml"

    exec_resp = client.post(
        "/api/playbooks/db-playbook-11.yaml/execute",
        json={"options": {"timeout": 120, "cleanup": True}},
    )
    exec_body = exec_resp.json()
    assert exec_resp.status_code == 200
    assert exec_body["exec_id"] == "run-11"
    assert exec_body["status"] == "pending"
