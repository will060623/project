from __future__ import annotations

import sys
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from llm.generator import (  # noqa: E402
    LAB_SAFE_TECHNIQUES,
    _apply_lab_safe_templates,
    _scenario_to_dict,
    _select_ttps,
)

from shared.models import AttackStep, Scenario  # noqa: E402


def test_scenario_to_dict_promotes_execution_fields_from_parameters() -> None:
    scenario = Scenario(
        scenario_name="promotion-check",
        description="check",
        steps=[
            AttackStep(
                description="step",
                technique="T1082 - System Information Discovery",
                parameters={
                    "command": "whoami",
                    "target": "attacker",
                    "expected_output": "root",
                    "execution_mode": "docker",
                },
            )
        ],
    )

    scenario_dict = _scenario_to_dict(scenario, "Linux")
    step = scenario_dict["steps"][0]

    assert step["command"] == "whoami"
    assert step["target"] == "attacker"
    assert step["expected_output"] == "root"
    assert step["execution_mode"] == "docker"


def test_lab_safe_templates_replace_non_runnable_commands() -> None:
    scenario_dict = {
        "scenario_name": "unsafe-demo",
        "description": "demo",
        "steps": [
            {
                "step": 1,
                "technique": "T1190 - Exploit Public-Facing Application",
                "description": "bad",
                "parameters": {
                    "command": "powershell.exe -ExecutionPolicy Bypass -File payload.ps1",
                },
            }
        ],
    }

    normalized = _apply_lab_safe_templates(scenario_dict)
    step = normalized["steps"][0]

    assert "/cgi-bin/cmd.sh?cmd=id" in step["command"]
    assert step["target"] == "attacker"
    assert step["expected_output"] == "uid="
    assert step["execution_mode"] == "docker"


def test_lab_safe_templates_override_semantically_misaligned_but_safe_commands() -> None:
    scenario_dict = {
        "scenario_name": "mismatch-demo",
        "description": "demo",
        "steps": [
            {
                "step": 1,
                "technique": "T1049 - System Network Connections Discovery",
                "description": "bad",
                "parameters": {
                    "command": "nmap -sS {{VICTIM_IP}}",
                    "target": "attacker",
                    "execution_mode": "docker",
                    "expected_output": "Nmap scan report for {{VICTIM_IP}}",
                },
            },
            {
                "step": 2,
                "technique": "T1083 - File and Directory Discovery",
                "description": "bad",
                "parameters": {
                    "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=ls+/home/victim/confidential'",
                    "target": "attacker",
                    "execution_mode": "docker",
                    "expected_output": "secrets.txt",
                },
            },
        ],
    }

    normalized = _apply_lab_safe_templates(scenario_dict)
    step_1 = normalized["steps"][0]
    step_2 = normalized["steps"][1]

    assert step_1["command"] == "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=ss+-ltn'"
    assert step_1["expected_output"] == "LISTEN"

    assert "sshpass" in step_2["command"]
    assert "ls /home/victim/confidential" in step_2["command"]
    assert step_2["expected_output"] == "secrets\\.txt"


def test_lab_safe_ttp_selection_stays_within_runnable_allowlist() -> None:
    ttps = _select_ttps("recon docker lab", num_steps=4, generation_profile="lab_safe")

    assert ttps
    assert all(ttp.technique_id in LAB_SAFE_TECHNIQUES for ttp in ttps)
