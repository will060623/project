from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

APP_ROOT = Path(__file__).resolve().parents[1]
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from main import app  # noqa: E402

from shared.models import AttackStep, Scenario  # noqa: E402


def _stub_scenario() -> Scenario:
    return Scenario(
        scenario_name="raw-generated",
        description="raw scenario from llm",
        steps=[
            AttackStep(
                description="placeholder",
                technique="T1082 - System Information Discovery",
                parameters={},
            )
        ],
    )


def _fake_pipeline(scenario_json: dict, platform: str = "linux"):
    _ = platform
    steps = scenario_json.get("steps", [])
    playbook_steps = []
    for index, step in enumerate(steps, start=1):
        technique = str(step.get("technique") or "")
        technique_id = technique.split(" - ", 1)[0] if " - " in technique else technique
        playbook_steps.append(
            {
                "step_id": f"step-{index:02d}",
                "technique_id": technique_id,
                "command": step.get("command") or step.get("parameters", {}).get("command", ""),
                "executor": "bash",
                "target_hint": step.get("target")
                or step.get("parameters", {}).get("target", "victim"),
                "expected_output": step.get("expected_output")
                or step.get("parameters", {}).get("expected_output", ""),
                "execution_mode": step.get("execution_mode")
                or step.get("parameters", {}).get("execution_mode", "docker"),
                "control": {"safety": "risky"},
            }
        )
    return (
        {"attack_chain": []},
        "dsl-version: scenario-dsl/1.1\n",
        {"steps": playbook_steps, "mapped_steps": len(playbook_steps), "metadata": {}},
    )


def test_generate_route_uses_observed_weak_facts_for_real_bof_path(monkeypatch) -> None:
    captured: dict[str, object] = {}

    monkeypatch.setattr("llm.generator.ScenarioGenerator._check_ollama", lambda self: None)
    monkeypatch.setattr(
        "llm.generator.ScenarioGenerator.generate_scenario",
        lambda self, **_kwargs: _stub_scenario(),
    )
    monkeypatch.setattr("routes.scenario.run_pipeline", _fake_pipeline)
    monkeypatch.setattr(
        "routes.scenario.db.save_scenario",
        lambda scenario_json, _dsl, playbook_ir: captured.update(
            {"scenario_json": scenario_json, "playbook_ir": playbook_ir}
        )
        or "scn-weak-1",
    )
    monkeypatch.setattr(
        "routes.scenario._request_execution_service_json",
        lambda method, path, *, json_body=None: {
            "profile": "docker_vulnerable",
            "web_surface": {
                "cgi_enabled": True,
                "ssh_root_login": True,
                "ssh_password_auth": True,
            },
            "binary_protections": {
                "requested": dict(json_body or {}),
                "observed": {
                    "aslr": "full",
                    "nx": "off",
                    "stack_canary": "off",
                    "pie": "off",
                    "relro": "off",
                },
            },
            "facts": [
                {"key": "cgi_enabled", "value": True, "source": "scan", "confidence": "observed"},
                {
                    "key": "target_binary_path",
                    "value": "/opt/attack-sim/targets/bin/bof_privesc",
                    "source": "scan",
                    "confidence": "observed",
                },
                {
                    "key": "bof_service_port",
                    "value": 31337,
                    "source": "scan",
                    "confidence": "observed",
                },
                {"key": "nx", "value": "off", "source": "scan", "confidence": "observed"},
                {"key": "stack_canary", "value": "off", "source": "scan", "confidence": "observed"},
                {"key": "pie", "value": "off", "source": "scan", "confidence": "observed"},
                {"key": "relro", "value": "off", "source": "scan", "confidence": "observed"},
            ],
        },
    )

    client = TestClient(app)
    response = client.post(
        "/api/generate",
        json={
            "attack_type": "web foothold to root",
            "campaign_theme": "web foothold to root",
            "environment_profile": "docker_vulnerable",
            "num_steps": 4,
            "backend": "ollama",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["scenario_id"] == "scn-weak-1"
    assert body["environment_profile"] == "docker_vulnerable"
    assert body["web_surface"]["cgi_enabled"] is True
    assert body["binary_protections"]["stack_canary"] == "off"
    assert any(f["key"] == "target_binary_path" for f in body["environment_facts"])
    assert len(body["steps"]) == 4
    assert body["steps"][0]["technique"].startswith("T1190")
    assert (
        "/opt/attack-sim/scripts/exploit_bof_target.py" in body["steps"][2]["parameters"]["command"]
    )
    assert body["steps"][3]["parameters"]["expected_output"] == "bof_privesc_root_ok"

    scenario_json = captured["scenario_json"]
    assert isinstance(scenario_json, dict)
    metadata = scenario_json["generation_context"]
    assert metadata["binary_protections"]["stack_canary"] == "off"
    assert metadata["environment_facts"][1]["key"] == "target_binary_path"


def test_generate_route_uses_observed_hardened_facts_for_blocked_bof_path(
    monkeypatch,
) -> None:
    captured: dict[str, object] = {}

    monkeypatch.setattr("llm.generator.ScenarioGenerator._check_ollama", lambda self: None)
    monkeypatch.setattr(
        "llm.generator.ScenarioGenerator.generate_scenario",
        lambda self, **_kwargs: _stub_scenario(),
    )
    monkeypatch.setattr("routes.scenario.run_pipeline", _fake_pipeline)
    monkeypatch.setattr(
        "routes.scenario.db.save_scenario",
        lambda scenario_json, _dsl, playbook_ir: captured.update(
            {"scenario_json": scenario_json, "playbook_ir": playbook_ir}
        )
        or "scn-hard-1",
    )
    monkeypatch.setattr(
        "routes.scenario._request_execution_service_json",
        lambda method, path, *, json_body=None: {
            "profile": "docker_defended",
            "web_surface": {
                "cgi_enabled": False,
                "ssh_root_login": False,
                "ssh_password_auth": True,
            },
            "binary_protections": {
                "requested": dict(json_body or {}),
                "observed": {
                    "aslr": "full",
                    "nx": "on",
                    "stack_canary": "strong",
                    "pie": "on",
                    "relro": "full",
                },
            },
            "facts": [
                {"key": "cgi_enabled", "value": False, "source": "scan", "confidence": "observed"},
                {
                    "key": "target_binary_path",
                    "value": "/opt/attack-sim/targets/bin/bof_privesc",
                    "source": "scan",
                    "confidence": "observed",
                },
                {
                    "key": "bof_service_port",
                    "value": 31337,
                    "source": "scan",
                    "confidence": "observed",
                },
                {"key": "nx", "value": "on", "source": "scan", "confidence": "observed"},
                {
                    "key": "stack_canary",
                    "value": "strong",
                    "source": "scan",
                    "confidence": "observed",
                },
                {"key": "pie", "value": "on", "source": "scan", "confidence": "observed"},
                {"key": "relro", "value": "full", "source": "scan", "confidence": "observed"},
            ],
        },
    )

    client = TestClient(app)
    response = client.post(
        "/api/generate",
        json={
            "attack_type": "web foothold to root",
            "campaign_theme": "web foothold to root",
            "environment_profile": "docker_defended",
            "num_steps": 5,
            "backend": "ollama",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["scenario_id"] == "scn-hard-1"
    assert body["environment_profile"] == "docker_defended"
    assert body["web_surface"]["cgi_enabled"] is False
    assert body["binary_protections"]["stack_canary"] == "strong"
    assert any(f["key"] == "target_binary_path" for f in body["environment_facts"])
    assert len(body["steps"]) == 5
    assert body["steps"][0]["technique"].startswith("T1078")
    assert "DIRECT_BOF_BLOCKED" in body["steps"][3]["parameters"]["command"]
    assert (
        body["steps"][3]["parameters"]["expected_output"] == "(DIRECT_BOF_BLOCKED|stack smashing)"
    )
    assert body["steps"][4]["parameters"]["expected_output"] == "ALT_LOCAL_ESC_RECON_COMPLETE"

    scenario_json = captured["scenario_json"]
    assert isinstance(scenario_json, dict)
    metadata = scenario_json["generation_context"]
    assert metadata["binary_protections"]["stack_canary"] == "strong"
    assert metadata["web_surface"]["cgi_enabled"] is False


def test_generate_route_uses_juice_shop_target_for_admin_access_path(monkeypatch) -> None:
    captured: dict[str, object] = {}

    monkeypatch.setattr("llm.generator.ScenarioGenerator._check_ollama", lambda self: None)
    monkeypatch.setattr(
        "llm.generator.ScenarioGenerator.generate_scenario",
        lambda self, **_kwargs: _stub_scenario(),
    )
    monkeypatch.setattr("routes.scenario.run_pipeline", _fake_pipeline)
    monkeypatch.setattr(
        "routes.scenario.db.save_scenario",
        lambda scenario_json, _dsl, playbook_ir: captured.update(
            {"scenario_json": scenario_json, "playbook_ir": playbook_ir}
        )
        or "scn-juice-1",
    )
    monkeypatch.setattr(
        "routes.scenario._request_execution_service_json",
        lambda method, path, *, json_body=None: {
            "profile": "docker_vulnerable",
            "target_id": "juice_shop_admin",
            "target": {
                "id": "juice_shop_admin",
                "type": "web_privilege_escalation",
                "base_url": "http://sim-juice-shop:3000",
            },
            "web_surface": {},
            "binary_protections": {
                "requested": {},
                "observed": {},
            },
            "facts": [
                {
                    "key": "target_id",
                    "value": "juice_shop_admin",
                    "source": "scan",
                    "confidence": "observed",
                },
                {
                    "key": "target_type",
                    "value": "web_privilege_escalation",
                    "source": "scan",
                    "confidence": "observed",
                },
                {
                    "key": "target_base_url",
                    "value": "http://sim-juice-shop:3000",
                    "source": "scan",
                    "confidence": "observed",
                },
                {
                    "key": "juice_shop_login_endpoint",
                    "value": "/rest/user/login",
                    "source": "scan",
                    "confidence": "observed",
                },
                {
                    "key": "juice_shop_admin_ui_path",
                    "value": "/#/administration",
                    "source": "scan",
                    "confidence": "observed",
                },
                {
                    "key": "juice_shop_admin_verify_api_path",
                    "value": "/rest/user/authentication-details/",
                    "source": "scan",
                    "confidence": "observed",
                },
                {
                    "key": "juice_shop_admin_ui_title",
                    "value": "Administration",
                    "source": "scan",
                    "confidence": "observed",
                },
                {
                    "key": "juice_shop_admin_ui_section",
                    "value": "Registered Users",
                    "source": "scan",
                    "confidence": "observed",
                },
            ],
        },
    )

    client = TestClient(app)
    response = client.post(
        "/api/generate",
        json={
            "attack_type": "web admin access",
            "campaign_theme": "obtain admin access on Juice Shop",
            "target_id": "juice_shop_admin",
            "num_steps": 5,
            "backend": "ollama",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["scenario_id"] == "scn-juice-1"
    assert body["target_id"] == "juice_shop_admin"
    assert len(body["steps"]) == 5
    assert body["steps"][0]["technique"].startswith("T1595")
    assert "juice_shop_admin_flow.py login-admin" in body["steps"][2]["parameters"]["command"]
    assert "verify-admin --base-url" in body["steps"][3]["parameters"]["command"]
    assert body["steps"][3]["parameters"]["expected_output"] == "ADMIN_API_ACCESS_VERIFIED"
    assert "verify-admin-ui --base-url" in body["steps"][4]["parameters"]["command"]
    assert body["steps"][4]["parameters"]["expected_output"] == "ADMIN_UI_ACCESS_VERIFIED"

    scenario_json = captured["scenario_json"]
    assert isinstance(scenario_json, dict)
    metadata = scenario_json["generation_context"]
    assert metadata["target_id"] == "juice_shop_admin"
