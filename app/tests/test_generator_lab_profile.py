from __future__ import annotations

import sys
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from llm.generator import (  # noqa: E402
    LAB_SAFE_TECHNIQUES,
    VM_SAFE_TECHNIQUES,
    _apply_lab_safe_templates,
    _apply_profile_templates,
    _compile_hardened_bof_assessment_scenario,
    _compile_real_bof_privesc_scenario,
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


def test_vm_safe_templates_replace_commands_with_vm_playbook_steps() -> None:
    scenario_dict = {
        "scenario_name": "vm-demo",
        "description": "demo",
        "steps": [
            {
                "step": 1,
                "technique": "T1014 - Rootkit",
                "description": "bad",
                "parameters": {
                    "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=whoami'",
                    "target": "attacker",
                    "execution_mode": "docker",
                    "expected_output": "uid=",
                },
            }
        ],
    }

    normalized = _apply_profile_templates(scenario_dict, generation_profile="vm_safe")
    step = normalized["steps"][0]

    assert "insmod /opt/modules/hello.ko" in step["command"]
    assert step["target"] == "victim"
    assert step["execution_mode"] == "vm"
    assert "hello" in step["expected_output"]


def test_vm_safe_ttp_selection_stays_within_vm_allowlist() -> None:
    ttps = _select_ttps("kernel rootkit persistence", num_steps=3, generation_profile="vm_safe")

    assert ttps
    assert all(ttp.technique_id in VM_SAFE_TECHNIQUES for ttp in ttps)


def test_hybrid_lab_templates_can_emit_vm_steps() -> None:
    scenario_dict = {
        "scenario_name": "hybrid-demo",
        "description": "demo",
        "steps": [
            {
                "step": 1,
                "technique": "T1082 - System Information Discovery",
                "description": "docker step",
                "parameters": {},
            },
            {
                "step": 2,
                "technique": "T1014 - Rootkit",
                "description": "vm step",
                "parameters": {},
            },
        ],
    }

    normalized = _apply_profile_templates(scenario_dict, generation_profile="hybrid_lab")

    assert normalized["steps"][0]["execution_mode"] == "vm"
    assert normalized["steps"][1]["execution_mode"] == "vm"


def test_selection_seed_biases_toward_bof_when_observed_protections_are_weak() -> None:
    from llm.generator import _compose_selection_seed
    from routes.scenario import GenerateRequest

    from shared.generation_contract import (
        EnvironmentFact,
        EnvironmentProfile,
        FactConfidence,
        FactSource,
    )

    req = GenerateRequest(
        attack_type="local privilege escalation",
        campaign_theme="container foothold to root",
        environment_profile=EnvironmentProfile.DOCKER_VULNERABLE,
        environment_facts=[
            EnvironmentFact(
                key="target_binary_path",
                value="/opt/attack-sim/targets/bin/bof_privesc",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="nx",
                value="off",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="stack_canary",
                value="off",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="pie",
                value="off",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="relro",
                value="off",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
        ],
    )

    seed = _compose_selection_seed(req.attack_type, req.to_generation_context())

    assert "buffer overflow" in seed
    assert "memory corruption" in seed


def test_selection_seed_biases_toward_recon_when_protections_are_hardened() -> None:
    from llm.generator import _compose_selection_seed
    from routes.scenario import GenerateRequest

    from shared.generation_contract import (
        EnvironmentFact,
        EnvironmentProfile,
        FactConfidence,
        FactSource,
    )

    req = GenerateRequest(
        attack_type="local privilege escalation",
        campaign_theme="container foothold to root",
        environment_profile=EnvironmentProfile.DOCKER_DEFENDED,
        environment_facts=[
            EnvironmentFact(
                key="target_binary_path",
                value="/opt/attack-sim/targets/bin/bof_privesc",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="nx",
                value="on",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="stack_canary",
                value="strong",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="pie",
                value="on",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="relro",
                value="full",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
        ],
    )

    seed = _compose_selection_seed(req.attack_type, req.to_generation_context())

    assert "mitigation reconnaissance" in seed
    assert "alternative local escalation" in seed


def test_generation_context_includes_protection_guidance_and_derived_validation() -> None:
    from llm.generator import _format_generation_context
    from routes.scenario import GenerateRequest

    from shared.generation_contract import (
        EnvironmentFact,
        EnvironmentProfile,
        FactConfidence,
        FactSource,
    )

    req = GenerateRequest(
        attack_type="local privilege escalation",
        environment_profile=EnvironmentProfile.DOCKER_DEFENDED,
        environment_facts=[
            EnvironmentFact(
                key="target_binary_path",
                value="/opt/attack-sim/targets/bin/bof_privesc",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="cgi_enabled",
                value=False,
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="nx",
                value="on",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="stack_canary",
                value="strong",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="pie",
                value="on",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="relro",
                value="full",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
        ],
    )

    block = _format_generation_context("Linux server", req.to_generation_context())

    assert "Strategy Guidance:" in block
    assert "Do not assume a BOF privilege-escalation path will work" in block
    assert "verify binary protections on /opt/attack-sim/targets/bin/bof_privesc" in block
    assert "validate that the CGI execution path is closed" in block


def test_real_bof_privesc_scenario_is_compiled_for_weak_protections() -> None:
    from routes.scenario import GenerateRequest

    from shared.generation_contract import (
        EnvironmentFact,
        EnvironmentProfile,
        FactConfidence,
        FactSource,
    )

    req = GenerateRequest(
        attack_type="container foothold to root",
        campaign_theme="web foothold to local privilege escalation",
        environment_profile=EnvironmentProfile.DOCKER_VULNERABLE,
        environment_facts=[
            EnvironmentFact(
                key="cgi_enabled",
                value=True,
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="target_binary_path",
                value="/opt/attack-sim/targets/bin/bof_privesc",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="bof_service_port",
                value=31337,
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="nx",
                value="off",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="stack_canary",
                value="off",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="pie",
                value="off",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="relro",
                value="off",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
        ],
    )

    compiled = _compile_real_bof_privesc_scenario(
        {"scenario_name": "generated", "description": "generated", "steps": []},
        generation_profile="lab_safe",
        generation_context=req.to_generation_context(),
    )

    assert len(compiled["steps"]) == 4
    assert compiled["steps"][0]["technique"].startswith("T1190")
    assert "cat /opt/attack-sim/targets/bin/bof_privesc.meta" in compiled["steps"][1]["command"]
    assert "/opt/attack-sim/scripts/exploit_bof_target.py" in compiled["steps"][2]["command"]
    assert compiled["steps"][2]["target"] == "victim"
    assert compiled["steps"][3]["expected_output"] == "bof_privesc_root_ok"


def test_real_bof_privesc_scenario_uses_ssh_foothold_when_cgi_is_closed() -> None:
    from routes.scenario import GenerateRequest

    from shared.generation_contract import (
        EnvironmentFact,
        EnvironmentProfile,
        FactConfidence,
        FactSource,
    )

    req = GenerateRequest(
        attack_type="container foothold to root",
        campaign_theme="closed web surface to local privilege escalation",
        environment_profile=EnvironmentProfile.DOCKER_DEFENDED,
        environment_facts=[
            EnvironmentFact(
                key="cgi_enabled",
                value=False,
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="target_binary_path",
                value="/opt/attack-sim/targets/bin/bof_privesc",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="nx",
                value="on",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="stack_canary",
                value="off",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="pie",
                value="off",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="relro",
                value="partial",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
        ],
    )

    compiled = _compile_real_bof_privesc_scenario(
        {"scenario_name": "generated", "description": "generated", "steps": []},
        generation_profile="lab_safe",
        generation_context=req.to_generation_context(),
    )

    assert compiled["steps"][0]["technique"].startswith("T1078")
    assert "sshpass" in compiled["steps"][0]["command"]


def test_hardened_bof_assessment_scenario_is_compiled_for_strong_protections() -> None:
    from routes.scenario import GenerateRequest

    from shared.generation_contract import (
        EnvironmentFact,
        EnvironmentProfile,
        FactConfidence,
        FactSource,
    )

    req = GenerateRequest(
        attack_type="container foothold to root",
        campaign_theme="web foothold against hardened target",
        environment_profile=EnvironmentProfile.DOCKER_DEFENDED,
        environment_facts=[
            EnvironmentFact(
                key="cgi_enabled",
                value=True,
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="target_binary_path",
                value="/opt/attack-sim/targets/bin/bof_privesc",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="nx",
                value="on",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="stack_canary",
                value="strong",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="pie",
                value="on",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="relro",
                value="full",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
        ],
    )

    compiled = _compile_hardened_bof_assessment_scenario(
        {"scenario_name": "generated", "description": "generated", "steps": []},
        generation_profile="lab_safe",
        generation_context=req.to_generation_context(),
    )

    assert len(compiled["steps"]) == 5
    assert compiled["steps"][0]["technique"].startswith("T1190")
    assert "cat /opt/attack-sim/targets/bin/bof_privesc.meta" in compiled["steps"][1]["command"]
    assert (
        "readelf -h -W -l -s /opt/attack-sim/targets/bin/bof_privesc"
        in compiled["steps"][2]["command"]
    )
    assert "DIRECT_BOF_BLOCKED" in compiled["steps"][3]["command"]
    assert compiled["steps"][3]["expected_output"] == "(DIRECT_BOF_BLOCKED|stack smashing)"
    assert compiled["steps"][4]["expected_output"] == "ALT_LOCAL_ESC_RECON_COMPLETE"


def test_hardened_bof_assessment_scenario_uses_ssh_when_cgi_is_closed() -> None:
    from routes.scenario import GenerateRequest

    from shared.generation_contract import (
        EnvironmentFact,
        EnvironmentProfile,
        FactConfidence,
        FactSource,
    )

    req = GenerateRequest(
        attack_type="container foothold to root",
        campaign_theme="closed surface hardened target",
        environment_profile=EnvironmentProfile.DOCKER_DEFENDED,
        environment_facts=[
            EnvironmentFact(
                key="cgi_enabled",
                value=False,
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="target_binary_path",
                value="/opt/attack-sim/targets/bin/bof_privesc",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="nx",
                value="on",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="stack_canary",
                value="strong",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="pie",
                value="on",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
            EnvironmentFact(
                key="relro",
                value="full",
                source=FactSource.SCAN,
                confidence=FactConfidence.OBSERVED,
            ),
        ],
    )

    compiled = _compile_hardened_bof_assessment_scenario(
        {"scenario_name": "generated", "description": "generated", "steps": []},
        generation_profile="lab_safe",
        generation_context=req.to_generation_context(),
    )

    assert compiled["steps"][0]["technique"].startswith("T1078")
    assert "sshpass" in compiled["steps"][0]["command"]
