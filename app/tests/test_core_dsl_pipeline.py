from __future__ import annotations

import sys
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from converter.pipeline import run_pipeline  # noqa: E402


def test_run_pipeline_preserves_core_execution_semantics() -> None:
    scenario_json = {
        "scenario_name": "core-dsl-preserve",
        "description": "dsl path",
        "steps": [
            {
                "technique": "T1190 - Exploit Public-Facing Application",
                "description": "entry",
                "command": "echo ingress",
                "target": "attacker",
                "expected_output": "ingress",
                "execution_mode": "docker",
                "depends_on": ["step-00"],
                "control": {"safety": "harmless", "on_fail": "stop", "timeout_sec": 55},
            }
        ],
    }

    dsl_dict, _dsl_yaml, playbook_ir = run_pipeline(scenario_json, platform="linux")

    attack_step = dsl_dict["attack_chain"][0]
    playbook_step = playbook_ir["steps"][0]

    assert attack_step["target"] == "attacker"
    assert attack_step["expected_output"] == "ingress"
    assert attack_step["depends_on"] == ["step-00"]
    assert attack_step["control"]["timeout_sec"] == 55

    assert playbook_step["command"] == "echo ingress"
    assert playbook_step["target_hint"] == "attacker"
    assert playbook_step["expected_output"] == "ingress"
    assert playbook_step["depends_on"] == ["step-00"]
    assert playbook_step["control"]["on_fail"] == "stop"
    assert playbook_step["control"]["safety"] == "harmless"
    assert playbook_step["control"]["timeout_sec"] == 55
    assert playbook_step["execution_mode"] == "docker"
