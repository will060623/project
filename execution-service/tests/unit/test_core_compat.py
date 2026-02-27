"""Core Service payload compatibility regression tests."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT.parent))

from shared.models import ExecuteRequest, ExecutionMode


LEGACY_PAYLOAD = {
    "playbook": {
        "scenario_name": "Legacy Recon",
        "steps": [
            {"technique": "T1059", "command": "whoami", "target": "victim"},
        ],
    },
    "timeout": 120,
    "cleanup": False,
    "execution_mode": "docker_only",
}


MODERN_PAYLOAD = {
    "playbook": {
        "scenario": "Modern Recon",
        "tests": [
            {
                "technique": "T1059",
                "command": "whoami",
                "target": "victim",
                "execution_mode": "docker",
                "expected_output": "root",
            }
        ],
        "variables": {"CUSTOM_VAR": "test"},
    },
    "options": {"timeout": 120, "cleanup": True},
    "variables": {"VICTIM_IP": "10.10.0.99"},
}


MIXED_PAYLOAD = {
    "playbook": {
        "scenario_name": "Mixed Attack",
        "tests": [
            {"technique": "T1059", "command": "whoami", "target": "victim"},
        ],
    },
    "execution_mode": "docker_only",
    "options": {"timeout": 60},
}


def test_legacy_payload_is_normalized() -> None:
    """scenario_name/steps/root options/legacy mode가 모두 호환되어야 한다."""
    request = ExecuteRequest.model_validate(LEGACY_PAYLOAD)

    assert request.playbook.scenario == "Legacy Recon"
    assert len(request.playbook.tests) == 1
    assert request.playbook.tests[0].technique == "T1059"
    assert request.playbook.tests[0].execution_mode == ExecutionMode.DOCKER
    assert request.options.timeout == 120
    assert request.options.cleanup is False


def test_modern_payload_passes_without_loss() -> None:
    """modern 형식은 필드 손실 없이 그대로 통과해야 한다."""
    request = ExecuteRequest.model_validate(MODERN_PAYLOAD)

    assert request.playbook.scenario == "Modern Recon"
    assert request.playbook.variables["CUSTOM_VAR"] == "test"
    assert request.playbook.tests[0].expected_output == "root"
    assert request.playbook.tests[0].execution_mode == ExecutionMode.DOCKER
    assert request.options.timeout == 120
    assert request.options.cleanup is True
    assert request.variables["VICTIM_IP"] == "10.10.0.99"


def test_mixed_payload_maps_legacy_fields() -> None:
    """혼합 형식에서 scenario_name/execution_mode 매핑이 유지되어야 한다."""
    request = ExecuteRequest.model_validate(MIXED_PAYLOAD)

    assert request.playbook.scenario == "Mixed Attack"
    assert len(request.playbook.tests) == 1
    assert request.playbook.tests[0].execution_mode == ExecutionMode.DOCKER
    assert request.options.timeout == 60
    assert request.options.cleanup is True
