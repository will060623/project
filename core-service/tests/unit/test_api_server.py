from __future__ import annotations

from src.api.server import create_app


class DummyClient:
    def __init__(self) -> None:
        self.base_url = "http://127.0.0.1:8000"
        self.submitted = None
        self.stream_calls = []

    def submit_core_payload(self, payload, *, timeout):
        self.submitted = {"payload": payload, "timeout": timeout}
        return {
            "scenario_id": "scn-1",
            "run_id": "run-1",
            "status": "pending",
            "source": "core_dsl_v1",
        }

    def start_stream_async(self, run_id, *, read_timeout):
        self.stream_calls.append({"run_id": run_id, "read_timeout": read_timeout})
        return None

    def list_executions(self, *, status=None, offset=0, limit=20):
        return {
            "items": [{"exec_id": "run-1", "status": status or "pending"}],
            "offset": offset,
            "limit": limit,
        }

    def get_status(self, run_id):
        return {"exec_id": run_id, "status": "running"}

    def get_result(self, run_id):
        return {"id": run_id, "status": "completed"}


def test_prepare_endpoint_normalizes_scenario_wrapper():
    app = create_app(client_factory=DummyClient)
    client = app.test_client()

    response = client.post(
        "/api/scenarios/prepare",
        json={
            "scenario": {
                "name": "wrapped-scenario",
                "description": "prepared",
                "steps": [
                    {
                        "ttp": "T1083",
                        "description": "discover files",
                        "command": "find /tmp -maxdepth 1 -type f",
                        "target": "victim",
                        "expected_output": "tmp",
                    }
                ],
            }
        },
    )

    assert response.status_code == 200
    payload = response.get_json()["payload"]
    assert payload["scenario"]["scenario_name"] == "wrapped-scenario"
    assert payload["scenario"]["steps"][0]["technique"] == "T1083"
    assert payload["scenario"]["steps"][0]["command"] == "find /tmp -maxdepth 1 -type f"
    assert payload["scenario"]["steps"][0]["expected_output"] == "tmp"


def test_execute_endpoint_forwards_payload_and_starts_stream():
    dummy = DummyClient()
    app = create_app(client_factory=lambda: dummy)
    client = app.test_client()

    response = client.post(
        "/api/execute",
        json={
            "scenario_name": "dsl-forward",
            "description": "forward",
            "steps": [
                {
                    "technique": "T1190",
                    "description": "ingress",
                    "command": "echo ingress",
                    "target": "attacker",
                    "expected_output": "ingress",
                    "timeout": 40,
                }
            ],
            "options": {"timeout": 40, "cleanup": True},
        },
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["run_id"] == "run-1"
    assert payload["stream_started"] is True
    assert payload["execution_status_url"].endswith("/api/status/run-1")
    assert dummy.submitted["payload"]["scenario"]["steps"][0]["command"] == "echo ingress"
    assert dummy.stream_calls[0]["run_id"] == "run-1"


def test_execution_proxy_endpoints_delegate_to_client():
    app = create_app(client_factory=DummyClient)
    client = app.test_client()

    list_response = client.get("/api/executions?status=failed&offset=1&limit=5")
    status_response = client.get("/api/executions/run-22")
    result_response = client.get("/api/executions/run-22/result")

    assert list_response.status_code == 200
    assert list_response.get_json()["items"][0]["status"] == "failed"
    assert status_response.get_json()["exec_id"] == "run-22"
    assert result_response.get_json()["status"] == "completed"
