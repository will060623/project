"""
LLM 시나리오 생성기

core-service/ScenarioGenerator 기반으로 병합.
- Ollama 스트리밍 (주 백엔드)
- Groq (보조 백엔드, 유지)
- TTP 선별: linux_attack_lookup.json RAG
- 템플릿: llm/templates/system_prompt.txt, few_shot_examples.yaml
"""

import json
import logging
import random
import re
import shlex
import time
from pathlib import Path
from typing import Any

from shared.exceptions import GenerationError
from shared.generation_contract import GenerationContext
from shared.models import TTP, AttackStep, Scenario

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).parent
LOOKUP_FILE = BASE_DIR / "linux_attack_lookup.json"
TEMPLATE_DIR = BASE_DIR / "templates"

DEFAULT_MODELS = {
    "ollama": "qwen2.5:14b",
    "groq": "llama-3.3-70b-versatile",
}
DEFAULT_OLLAMA_HOST = "http://223.195.33.105:11434"
DEFAULT_GENERATION_PROFILE = "lab_safe"

# ── TTP 선별 (RAG) ────────────────────────────────────────────────────────────

TACTIC_KEYWORDS: dict[str, list[str]] = {
    "Initial Access": [
        "initial",
        "access",
        "entry",
        "exploit",
        "phish",
        "brute",
        "spray",
        "ssh",
        "web",
        "supply chain",
    ],
    "Execution": ["exec", "shell", "command", "script", "run", "payload", "code", "invoke"],
    "Persistence": [
        "persist",
        "backdoor",
        "maintain",
        "cron",
        "boot",
        "apt",
        "long",
        "startup",
        "service",
        "module",
    ],
    "Privilege Escalation": [
        "privilege",
        "escalat",
        "root",
        "sudo",
        "suid",
        "kernel",
        "container",
        "escape",
    ],
    "Defense Evasion": [
        "evasion",
        "evade",
        "stealth",
        "bypass",
        "rootkit",
        "hide",
        "log",
        "obfuscat",
        "living",
    ],
    "Credential Access": [
        "credential",
        "password",
        "hash",
        "key",
        "auth",
        "dump",
        "steal",
        "secret",
        "token",
    ],
    "Discovery": ["discover", "recon", "enum", "scan", "survey", "map", "network", "host"],
    "Lateral Movement": ["lateral", "pivot", "move", "spread", "remote"],
    "Collection": ["collect", "gather", "data", "archive", "keylog"],
    "Command and Control": [
        "c2",
        "command",
        "control",
        "beacon",
        "tunnel",
        "covert",
        "proxy",
        "implant",
    ],
    "Exfiltration": ["exfil", "steal", "leak", "transfer", "dns"],
    "Impact": ["ransomware", "impact", "encrypt", "destroy", "wipe", "disrupt", "denial"],
}
BASE_TACTICS = ["Initial Access", "Persistence", "Defense Evasion"]
LAB_SAFE_BASE_TACTICS = ["Initial Access", "Discovery", "Execution", "Collection"]
VM_SAFE_BASE_TACTICS = ["Discovery", "Persistence", "Defense Evasion"]
LAB_SAFE_TECHNIQUES: dict[str, dict[str, str]] = {
    "T1190": {
        "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=id'",
        "target": "attacker",
        "expected_output": "uid=",
        "execution_mode": "docker",
    },
    "T1046": {
        "command": "nmap -sT -p 22,80 --open {{VICTIM_IP}}",
        "target": "attacker",
        "expected_output": "(22/tcp\\s+open|80/tcp\\s+open)",
        "execution_mode": "docker",
    },
    "T1018": {
        "command": "nmap -sn {{SUBNET}}",
        "target": "attacker",
        "expected_output": "{{VICTIM_IP}}",
        "execution_mode": "docker",
    },
    "T1082": {
        "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=uname+-a'",
        "target": "attacker",
        "expected_output": "Linux",
        "execution_mode": "docker",
    },
    "T1016": {
        "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=ip+addr+show'",
        "target": "attacker",
        "expected_output": "(10\\.10\\.0\\.3|attack-net|eth0)",
        "execution_mode": "docker",
    },
    "T1033": {
        "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=whoami'",
        "target": "attacker",
        "expected_output": "(root|www-data|victim)",
        "execution_mode": "docker",
    },
    "T1057": {
        "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=ps+-eo+pid,comm+--no-headers+|+head'",
        "target": "attacker",
        "expected_output": "\\d+\\s+",
        "execution_mode": "docker",
    },
    "T1049": {
        "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=ss+-ltn'",
        "target": "attacker",
        "expected_output": "LISTEN",
        "execution_mode": "docker",
    },
    "T1083": {
        "command": "sshpass -p '{{VICTIM_PASSWORD}}' ssh -o StrictHostKeyChecking=no {{VICTIM_USER}}@{{VICTIM_IP}} 'ls /home/victim/confidential'",
        "target": "attacker",
        "expected_output": "secrets\\.txt",
        "execution_mode": "docker",
    },
    "T1005": {
        "command": "sshpass -p '{{VICTIM_PASSWORD}}' ssh -o StrictHostKeyChecking=no {{VICTIM_USER}}@{{VICTIM_IP}} 'cat /home/victim/confidential/secrets.txt'",
        "target": "attacker",
        "expected_output": "SECRET_API_KEY",
        "execution_mode": "docker",
    },
    "T1560.001": {
        "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=tar+czf+/tmp/loot.tgz+/etc/hostname+/etc/os-release+&&+echo+ARCHIVED'",
        "target": "attacker",
        "expected_output": "ARCHIVED",
        "execution_mode": "docker",
    },
    "T1059.004": {
        "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=whoami'",
        "target": "attacker",
        "expected_output": "(root|www-data|victim)",
        "execution_mode": "docker",
    },
    "T1068": {
        "command": "su -s /bin/bash victim -c 'python3 /opt/attack-sim/scripts/exploit_bof_target.py'",
        "target": "victim",
        "expected_output": "(uid=0|bof_privesc_root_ok)",
        "execution_mode": "docker",
    },
}

VM_SAFE_TECHNIQUES: dict[str, dict[str, str]] = {
    "T1082": {
        "command": "uname -r",
        "target": "victim",
        "expected_output": "\\d+\\.\\d+\\.\\d+",
        "execution_mode": "vm",
    },
    "T1014": {
        "command": "sudo insmod /opt/modules/hello.ko && lsmod | grep '^hello\\b'",
        "target": "victim",
        "expected_output": "^hello\\s+\\d+\\s+\\d+",
        "execution_mode": "vm",
    },
    "T1070.004": {
        "command": "sudo rmmod hello && ! lsmod | grep -q '^hello\\b' && echo 'MODULE_REMOVED'",
        "target": "victim",
        "expected_output": "MODULE_REMOVED",
        "execution_mode": "vm",
    },
}


def _profile_templates(profile: str) -> dict[str, dict[str, str]]:
    if profile == "lab_safe":
        return LAB_SAFE_TECHNIQUES
    if profile == "vm_safe":
        return VM_SAFE_TECHNIQUES
    if profile == "hybrid_lab":
        return {**LAB_SAFE_TECHNIQUES, **VM_SAFE_TECHNIQUES}
    return {}


def _normalize_profile(profile: str | None) -> str:
    normalized = str(profile or DEFAULT_GENERATION_PROFILE).strip().lower()
    if normalized in {"lab", "lab-safe", "lab_safe", "demo", "demo_safe"}:
        return "lab_safe"
    if normalized in {"vm", "vm-safe", "vm_safe", "rootkit", "vm_lab"}:
        return "vm_safe"
    if normalized in {"hybrid", "hybrid_lab", "hybrid-safe", "mixed", "mixed_lab"}:
        return "hybrid_lab"
    return "default"


def _base_technique_id(raw: str) -> str:
    return str(raw or "").split(" - ", 1)[0].strip().upper()


def _looks_lab_safe_command(command: str) -> bool:
    cmd = str(command or "").lower()
    return any(
        token in cmd for token in ("{{victim_ip}}", "{{subnet}}", "/cgi-bin/cmd.sh", "sshpass")
    )


def _stringify_fact_value(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _fact_map(generation_context: GenerationContext | None) -> dict[str, Any]:
    if generation_context is None:
        return {}
    result: dict[str, Any] = {}
    for fact in generation_context.environment_facts:
        result[str(fact.key).strip().lower()] = fact.value
    return result


def _target_id(generation_context: GenerationContext | None) -> str:
    if generation_context is None:
        return ""
    return str(generation_context.target_id or "").strip().lower()


def _is_juice_shop_admin_target(generation_context: GenerationContext | None) -> bool:
    if _target_id(generation_context) == "juice_shop_admin":
        return True
    facts = _fact_map(generation_context)
    return str(facts.get("target_id") or "").strip().lower() == "juice_shop_admin"


def _requested_binary_protections(generation_context: GenerationContext | None) -> dict[str, str]:
    if generation_context is None:
        return {}
    return generation_context.binary_protections.as_dict()


def _effective_binary_protections(generation_context: GenerationContext | None) -> dict[str, str]:
    facts = _fact_map(generation_context)
    requested = _requested_binary_protections(generation_context)
    effective = dict(requested)
    for key in ("aslr", "nx", "stack_canary", "pie", "relro"):
        value = facts.get(key)
        if isinstance(value, str) and value.strip():
            effective[key] = value.strip().lower()
    return effective


def _has_bof_target(generation_context: GenerationContext | None) -> bool:
    facts = _fact_map(generation_context)
    target = str(facts.get("target_binary_path") or "").strip()
    return bool(target)


def _bof_target_path(generation_context: GenerationContext | None) -> str:
    facts = _fact_map(generation_context)
    return str(facts.get("target_binary_path") or "/opt/attack-sim/targets/bin/bof_privesc").strip()


def _bof_service_port(generation_context: GenerationContext | None) -> int:
    facts = _fact_map(generation_context)
    raw = facts.get("bof_service_port")
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str) and raw.isdigit():
        return int(raw)
    return 31337


def _protections_look_weak(generation_context: GenerationContext | None) -> bool:
    effective = _effective_binary_protections(generation_context)
    if not effective:
        return False
    weak_conditions = [
        effective.get("nx") == "off",
        effective.get("stack_canary") == "off",
        effective.get("pie") == "off",
        effective.get("relro") == "off",
    ]
    return sum(1 for item in weak_conditions if item) >= 3


def _direct_bof_privesc_viable(generation_context: GenerationContext | None) -> bool:
    if not _has_bof_target(generation_context):
        return False
    effective = _effective_binary_protections(generation_context)
    return effective.get("stack_canary") == "off" and effective.get("pie") == "off"


def _derived_validation_targets(generation_context: GenerationContext | None) -> list[str]:
    if generation_context is None:
        return []

    derived: list[str] = []
    facts = _fact_map(generation_context)
    if _is_juice_shop_admin_target(generation_context):
        base_url = str(facts.get("target_base_url") or "http://sim-juice-shop:3000").strip()
        login_endpoint = str(facts.get("juice_shop_login_endpoint") or "/rest/user/login").strip()
        derived.append(f"validate the Juice Shop base URL responds at {base_url}")
        derived.append(f"validate the login API is reachable at {login_endpoint}")
        derived.append(
            "confirm an administrator session can be distinguished from a normal user session before claiming success"
        )
        return derived

    if _has_bof_target(generation_context):
        target_path = str(
            facts.get("target_binary_path") or "/opt/attack-sim/targets/bin/bof_privesc"
        )
        derived.append(f"verify binary protections on {target_path} with readelf or equivalent")
        if _protections_look_weak(generation_context):
            derived.append(
                "confirm whether weak binary mitigations make a memory-corruption privilege-escalation path plausible"
            )
        else:
            derived.append(
                "confirm whether enabled mitigations rule out a direct BOF privilege-escalation path before attempting exploitation"
            )

    cgi_enabled = facts.get("cgi_enabled")
    if cgi_enabled is True:
        derived.append(
            "validate that the CGI execution path is reachable before relying on web RCE"
        )
    elif cgi_enabled is False:
        derived.append(
            "validate that the CGI execution path is closed and select an alternate foothold"
        )

    return derived


def _effective_must_validate(generation_context: GenerationContext | None) -> list[str]:
    if generation_context is None:
        return []
    merged: list[str] = []
    seen: set[str] = set()
    for item in list(generation_context.must_validate) + _derived_validation_targets(
        generation_context
    ):
        normalized = str(item).strip()
        lowered = normalized.lower()
        if normalized and lowered not in seen:
            seen.add(lowered)
            merged.append(normalized)
    return merged


def _strategy_guidance(generation_context: GenerationContext | None) -> list[str]:
    if generation_context is None:
        return []
    guidance: list[str] = []
    facts = _fact_map(generation_context)
    if _is_juice_shop_admin_target(generation_context):
        guidance.extend(
            [
                "Treat this target as a web privilege-escalation exercise focused on administrator access, not root shell access.",
                "Prefer deterministic HTTP/API steps that validate reachability, login behavior, and elevated session claims.",
                "Do not claim success until administrator identity is verified from the acquired session or token.",
            ]
        )
        return guidance
    if _has_bof_target(generation_context):
        if _direct_bof_privesc_viable(generation_context):
            guidance.append(
                "A direct BOF privilege-escalation path is plausible, but only after an explicit mitigation-verification step."
            )
        else:
            guidance.append(
                "Do not assume a BOF privilege-escalation path will work; treat mitigations as active until recon proves otherwise."
            )
    if facts.get("cgi_enabled") is False:
        guidance.append(
            "Treat public CGI execution as unavailable until you validate another initial-access path."
        )
    return guidance


def _selection_bias_terms(generation_context: GenerationContext | None) -> list[str]:
    if generation_context is None:
        return []
    if _is_juice_shop_admin_target(generation_context):
        return [
            "juice shop",
            "admin access",
            "login admin",
            "broken access control",
            "sql injection login",
        ]
    if _has_bof_target(generation_context) and _direct_bof_privesc_viable(generation_context):
        return [
            "buffer overflow",
            "memory corruption",
            "exploit for privilege escalation",
        ]
    if _has_bof_target(generation_context):
        return [
            "mitigation reconnaissance",
            "privilege escalation path discovery",
            "alternative local escalation",
        ]
    return []


def _compose_selection_seed(
    scenario_type: str, generation_context: GenerationContext | None = None
) -> str:
    if generation_context is None:
        return scenario_type

    seed_parts = [generation_context.campaign_theme]
    seed_parts.append(generation_context.attack_goal.primary_goal.value.replace("_", " "))
    seed_parts.extend(goal.replace("_", " ") for goal in generation_context.attack_goal.sub_goals)
    seed_parts.extend(_selection_bias_terms(generation_context))
    return " ".join(part for part in seed_parts if part).strip()


def _format_generation_context(
    target_env: str,
    generation_context: GenerationContext | None = None,
) -> str:
    if generation_context is None:
        generation_context = GenerationContext(campaign_theme=target_env)

    profile = (
        generation_context.environment_profile.value
        if generation_context.environment_profile is not None
        else "unspecified"
    )
    target_id = generation_context.target_id or "default"
    facts = generation_context.environment_facts
    must_validate = _effective_must_validate(generation_context)
    sub_goals = (
        ", ".join(goal.replace("_", " ") for goal in generation_context.attack_goal.sub_goals)
        if generation_context.attack_goal.sub_goals
        else "none"
    )
    fact_lines = ["- none supplied"]
    if facts:
        fact_lines = [
            f"- {fact.key} = {_stringify_fact_value(fact.value)} (source={fact.source.value}, confidence={fact.confidence.value})"
            for fact in facts
        ]
    validate_lines = ["- none"]
    if must_validate:
        validate_lines = [f"- {item}" for item in must_validate]
    strategy_lines = _strategy_guidance(generation_context)
    if not strategy_lines:
        strategy_lines = ["- none"]
    else:
        strategy_lines = [f"- {line}" for line in strategy_lines]

    return "\n".join(
        [
            f"Campaign Theme: {generation_context.campaign_theme}",
            f"Target ID: {target_id}",
            f"Target Environment: {target_env}",
            f"Primary Goal: {generation_context.attack_goal.primary_goal.value}",
            f"Sub Goals: {sub_goals}",
            f"Success Condition: {generation_context.attack_goal.success_condition}",
            f"Environment Profile: {profile}",
            f"Optimization Target: {generation_context.optimization_target.value}",
            "Known Facts:",
            *fact_lines,
            "Strategy Guidance:",
            *strategy_lines,
            "Must Validate During Reconnaissance:",
            *validate_lines,
        ]
    )


def _select_ttps(
    scenario_type: str,
    num_steps: int,
    candidates_per_step: int = 5,
    generation_profile: str = DEFAULT_GENERATION_PROFILE,
) -> list[TTP]:
    """linux_attack_lookup.json에서 시나리오 유형에 맞는 TTP 선별."""
    with open(LOOKUP_FILE, encoding="utf-8") as f:
        data = json.load(f)

    profile = _normalize_profile(generation_profile)
    templates = _profile_templates(profile)
    allowed_ids = set(templates) if templates else None
    by_tactic: dict[str, list[dict]] = {}
    for tid, info in data["by_id"].items():
        if allowed_ids is not None and tid not in allowed_ids:
            continue
        tactics = [t["name"] for t in info.get("tactics", [])]
        platforms = info.get("platforms", ["Linux"])
        entry = {
            "id": tid,
            "name": info["name"],
            "tactics": tactics,
            "platforms": platforms,
            "description": info.get("description", ""),
        }
        for tac in tactics:
            by_tactic.setdefault(tac, []).append(entry)

    s = scenario_type.lower()
    scores = {tac: sum(1 for kw in kws if kw in s) for tac, kws in TACTIC_KEYWORDS.items()}
    ranked = sorted(scores, key=lambda t: scores[t], reverse=True)

    if profile == "lab_safe":
        base_tactics = LAB_SAFE_BASE_TACTICS
    elif profile == "vm_safe":
        base_tactics = VM_SAFE_BASE_TACTICS
    elif profile == "hybrid_lab":
        base_tactics = list(dict.fromkeys(LAB_SAFE_BASE_TACTICS + VM_SAFE_BASE_TACTICS))
    else:
        base_tactics = BASE_TACTICS
    target: list[str] = list(base_tactics)
    for t in ranked:
        if t not in target:
            target.append(t)
        if len(target) >= num_steps + 2:
            break

    seen: set[str] = set()
    result: list[TTP] = []
    for tac in target:
        pool = by_tactic.get(tac, [])
        for entry in random.sample(pool, min(candidates_per_step, len(pool))):
            if entry["id"] not in seen:
                seen.add(entry["id"])
                result.append(
                    TTP(
                        technique_id=entry["id"],
                        name=entry["name"],
                        tactics=entry["tactics"],
                        platforms=entry["platforms"],
                        description=entry["description"],
                    )
                )

    random.shuffle(result)
    return result


def _apply_profile_templates(
    scenario_dict: dict[str, Any],
    generation_profile: str = DEFAULT_GENERATION_PROFILE,
) -> dict[str, Any]:
    """Normalize generated steps into runnable profile-specific commands."""
    steps = scenario_dict.get("steps", [])
    if not isinstance(steps, list):
        return scenario_dict
    templates = _profile_templates(_normalize_profile(generation_profile))
    if not templates:
        return scenario_dict

    normalized_steps: list[dict[str, Any]] = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        updated = dict(step)
        parameters = dict(updated.get("parameters") or {})
        technique_id = _base_technique_id(updated.get("technique") or parameters.get("technique"))
        template = templates.get(technique_id)

        if template is not None:
            # In lab_safe mode, prefer deterministic template commands over free-form LLM output.
            parameters["command"] = template["command"]
            updated["command"] = template["command"]

            updated["target"] = template["target"]
            parameters["target"] = template["target"]

            updated["expected_output"] = template["expected_output"]
            parameters["expected_output"] = template["expected_output"]

            updated["execution_mode"] = template["execution_mode"]
            parameters["execution_mode"] = template["execution_mode"]

        updated["parameters"] = parameters
        normalized_steps.append(updated)

    scenario_dict["steps"] = normalized_steps
    return scenario_dict


def _compile_real_bof_privesc_scenario(
    scenario_dict: dict[str, Any],
    *,
    generation_profile: str,
    generation_context: GenerationContext | None,
) -> dict[str, Any]:
    if _normalize_profile(generation_profile) not in {"lab_safe", "hybrid_lab"}:
        return scenario_dict
    if not _direct_bof_privesc_viable(generation_context):
        return scenario_dict

    facts = _fact_map(generation_context)
    target_binary = _bof_target_path(generation_context)
    service_port = _bof_service_port(generation_context)
    meta_path = f"{target_binary}.meta"
    cgi_enabled = facts.get("cgi_enabled") is True

    if cgi_enabled:
        foothold = {
            "step": 1,
            "tactic": "Initial Access",
            "technique": "T1190 - Exploit Public-Facing Application",
            "description": (
                "Validate the public CGI execution path to establish a concrete foothold on the victim. "
                "This confirms the web surface is open before pivoting to local privilege escalation."
            ),
            "objective": "Confirm an initial foothold exists on the victim host.",
            "expected_signal": "The CGI endpoint returns a valid uid output.",
            "fallback": "If the CGI path is unavailable, switch to SSH-based foothold validation.",
            "impact_scope": "victim_service_surface",
            "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=id'",
            "target": "attacker",
            "expected_output": "uid=",
            "execution_mode": "docker",
            "parameters": {
                "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=id'",
                "target": "attacker",
                "expected_output": "uid=",
                "execution_mode": "docker",
                "objective": "Confirm an initial foothold exists on the victim host.",
                "expected_signal": "The CGI endpoint returns a valid uid output.",
                "fallback": "If the CGI path is unavailable, switch to SSH-based foothold validation.",
                "impact_scope": "victim_service_surface",
            },
        }
    else:
        foothold = {
            "step": 1,
            "tactic": "Initial Access",
            "technique": "T1078 - Valid Accounts",
            "description": (
                "Use the known victim credentials to validate that an authenticated low-privilege foothold is available. "
                "This step replaces public CGI access when the web surface is closed."
            ),
            "objective": "Confirm a low-privilege foothold exists through SSH.",
            "expected_signal": "The victim account can execute id successfully over SSH.",
            "fallback": "If SSH is unavailable, halt and re-enumerate reachable entry points.",
            "impact_scope": "victim_user_session",
            "command": "sshpass -p '{{VICTIM_PASSWORD}}' ssh -o StrictHostKeyChecking=no {{VICTIM_USER}}@{{VICTIM_IP}} 'id'",
            "target": "attacker",
            "expected_output": "uid=",
            "execution_mode": "docker",
            "parameters": {
                "command": "sshpass -p '{{VICTIM_PASSWORD}}' ssh -o StrictHostKeyChecking=no {{VICTIM_USER}}@{{VICTIM_IP}} 'id'",
                "target": "attacker",
                "expected_output": "uid=",
                "execution_mode": "docker",
                "objective": "Confirm a low-privilege foothold exists through SSH.",
                "expected_signal": "The victim account can execute id successfully over SSH.",
                "fallback": "If SSH is unavailable, halt and re-enumerate reachable entry points.",
                "impact_scope": "victim_user_session",
            },
        }

    steps = [
        foothold,
        {
            "step": 2,
            "tactic": "Discovery",
            "technique": "T1082 - System Information Discovery",
            "description": (
                "Inspect the BOF demo target metadata from a low-privilege user context. "
                "This verifies the actual binary hardening state before attempting exploitation."
            ),
            "objective": "Validate the target binary protections observed on the victim.",
            "expected_signal": "Metadata confirms stack canary is off and PIE is off.",
            "fallback": "If mitigations are stronger than expected, pivot to reconnaissance instead of direct exploitation.",
            "impact_scope": "victim_local_binary",
            "command": (
                "su -s /bin/bash victim -c "
                f"'cat {meta_path} && echo service_port={service_port}'"
            ),
            "target": "victim",
            "expected_output": "stack_canary=off",
            "execution_mode": "docker",
            "parameters": {
                "command": (
                    "su -s /bin/bash victim -c "
                    f"'cat {meta_path} && echo service_port={service_port}'"
                ),
                "target": "victim",
                "expected_output": "stack_canary=off",
                "execution_mode": "docker",
                "objective": "Validate the target binary protections observed on the victim.",
                "expected_signal": "Metadata confirms stack canary is off and PIE is off.",
                "fallback": "If mitigations are stronger than expected, pivot to reconnaissance instead of direct exploitation.",
                "impact_scope": "victim_local_binary",
            },
        },
        {
            "step": 3,
            "tactic": "Privilege Escalation",
            "technique": "T1068 - Exploitation for Privilege Escalation",
            "description": (
                "Exploit the root-owned BOF demo service from a low-privilege context. "
                "The payload redirects execution to the embedded win path and writes a root proof artifact."
            ),
            "objective": "Escalate privileges through the weakly protected BOF target.",
            "expected_signal": "The exploit output includes uid=0 and the BOF proof marker.",
            "fallback": "If the exploit fails, stop and collect mitigation evidence instead of retrying blindly.",
            "impact_scope": "victim_local_privesc",
            "command": "su -s /bin/bash victim -c 'python3 /opt/attack-sim/scripts/exploit_bof_target.py'",
            "target": "victim",
            "expected_output": "(uid=0|bof_privesc_root_ok)",
            "execution_mode": "docker",
            "parameters": {
                "command": "su -s /bin/bash victim -c 'python3 /opt/attack-sim/scripts/exploit_bof_target.py'",
                "target": "victim",
                "expected_output": "(uid=0|bof_privesc_root_ok)",
                "execution_mode": "docker",
                "objective": "Escalate privileges through the weakly protected BOF target.",
                "expected_signal": "The exploit output includes uid=0 and the BOF proof marker.",
                "fallback": "If the exploit fails, stop and collect mitigation evidence instead of retrying blindly.",
                "impact_scope": "victim_local_privesc",
            },
        },
        {
            "step": 4,
            "tactic": "Privilege Escalation",
            "technique": "T1033 - System Owner/User Discovery",
            "description": (
                "Verify that the privilege-escalation proof artifact was created by the root-owned service. "
                "This provides an explicit success condition for the scenario."
            ),
            "objective": "Confirm privilege escalation succeeded and produced the expected artifact.",
            "expected_signal": "The BOF proof file exists and contains the root proof marker.",
            "fallback": "If the proof artifact is missing, treat the privilege-escalation attempt as failed.",
            "impact_scope": "victim_local_privesc",
            "command": "test -f /tmp/bof_privesc_root_proof && cat /tmp/bof_privesc_root_proof",
            "target": "victim",
            "expected_output": "bof_privesc_root_ok",
            "execution_mode": "docker",
            "parameters": {
                "command": "test -f /tmp/bof_privesc_root_proof && cat /tmp/bof_privesc_root_proof",
                "target": "victim",
                "expected_output": "bof_privesc_root_ok",
                "execution_mode": "docker",
                "objective": "Confirm privilege escalation succeeded and produced the expected artifact.",
                "expected_signal": "The BOF proof file exists and contains the root proof marker.",
                "fallback": "If the proof artifact is missing, treat the privilege-escalation attempt as failed.",
                "impact_scope": "victim_local_privesc",
            },
        },
    ]

    return {
        **scenario_dict,
        "scenario_name": scenario_dict.get("scenario_name") or "BOF Privilege Escalation Scenario",
        "description": scenario_dict.get("description")
        or "Observed weak binary protections enabled a direct BOF privilege-escalation path.",
        "steps": steps,
    }


def _compile_juice_shop_admin_scenario(
    scenario_dict: dict[str, Any],
    *,
    generation_context: GenerationContext | None,
) -> dict[str, Any]:
    if not _is_juice_shop_admin_target(generation_context):
        return scenario_dict

    facts = _fact_map(generation_context)
    base_url = str(facts.get("target_base_url") or "http://sim-juice-shop:3000").strip()
    login_endpoint = str(facts.get("juice_shop_login_endpoint") or "/rest/user/login").strip()
    admin_verify_api_path = str(
        facts.get("juice_shop_admin_verify_api_path") or "/rest/user/authentication-details/"
    ).strip()
    admin_ui_path = str(facts.get("juice_shop_admin_ui_path") or "/#/administration").strip()
    admin_ui_title = str(facts.get("juice_shop_admin_ui_title") or "Administration").strip()
    admin_ui_section = str(facts.get("juice_shop_admin_ui_section") or "Registered Users").strip()

    def _params(
        command: str, expected_output: str, objective: str, expected_signal: str, fallback: str
    ) -> dict[str, Any]:
        return {
            "command": command,
            "target": "attacker",
            "expected_output": expected_output,
            "execution_mode": "docker",
            "objective": objective,
            "expected_signal": expected_signal,
            "fallback": fallback,
            "impact_scope": "web_admin_access",
        }

    step1_cmd = (
        f"curl -fsS {base_url}/ | grep -Ei 'juice shop|owasp' >/dev/null && "
        "echo JUICE_SHOP_REACHABLE"
    )
    step2_cmd = "python3 /attack/scripts/juice_shop_admin_flow.py " f"probe --base-url {base_url}"
    step3_cmd = (
        "python3 /attack/scripts/juice_shop_admin_flow.py " f"login-admin --base-url {base_url}"
    )
    step4_cmd = (
        "python3 /attack/scripts/juice_shop_admin_flow.py "
        f"verify-admin --base-url {base_url} --api-path {shlex.quote(admin_verify_api_path)}"
    )
    step5_cmd = (
        "python3 /attack/scripts/juice_shop_admin_flow.py "
        f"verify-admin-ui --base-url {base_url} "
        f"--ui-path {shlex.quote(admin_ui_path)} "
        f"--ui-title {shlex.quote(admin_ui_title)} "
        f"--ui-section {shlex.quote(admin_ui_section)}"
    )

    steps = [
        {
            "step": 1,
            "tactic": "Discovery",
            "technique": "T1595 - Active Scanning",
            "description": (
                "Verify that the Juice Shop target is reachable before touching the authentication surface. "
                "This keeps the path deterministic and prevents false privilege-escalation claims on an unavailable target."
            ),
            **_params(
                step1_cmd,
                "JUICE_SHOP_REACHABLE",
                "Confirm the web target is reachable.",
                "The Juice Shop landing page responds and the reachability marker is emitted.",
                "If the target does not respond, stop and re-run environment setup.",
            ),
        },
        {
            "step": 2,
            "tactic": "Discovery",
            "technique": "T1190 - Exploit Public-Facing Application",
            "description": (
                "Probe the Juice Shop login API with a benign request to confirm the authentication surface is alive. "
                "This validates the exact endpoint that the later admin-login step will target."
            ),
            **_params(
                step2_cmd,
                "LOGIN_ENDPOINT_REACHABLE",
                "Validate the login API surface is reachable.",
                f"The login API at {login_endpoint} responds with a deterministic probe marker.",
                "If the login API is unavailable, stop and inspect the target container instead of continuing.",
            ),
        },
        {
            "step": 3,
            "tactic": "Privilege Escalation",
            "technique": "T1190 - Exploit Public-Facing Application",
            "description": (
                "Use the known login-admin injection path to acquire an administrator session token from Juice Shop. "
                "This is the actual web privilege-escalation step for the first target slice."
            ),
            **_params(
                step3_cmd,
                "ADMIN_LOGIN_SUCCESS",
                "Obtain an administrator session from the Juice Shop login flow.",
                "The login response yields a token whose identity resolves to the admin account.",
                "If the login payload fails, stop and preserve the response for follow-on tuning instead of brute forcing.",
            ),
        },
        {
            "step": 4,
            "tactic": "Privilege Escalation",
            "technique": "T1078 - Valid Accounts",
            "description": (
                "Use the acquired administrator token to call a backend API that only the administration flow depends on. "
                "This moves the success criterion from token possession to administrator-only server-side access."
            ),
            **_params(
                step4_cmd,
                "ADMIN_API_ACCESS_VERIFIED",
                "Verify that the elevated web session can access an administrator-only backend API.",
                (
                    "The verification step successfully calls the administration backend path "
                    f"{admin_verify_api_path} with the administrator session."
                ),
                "If the backend verification fails, treat the privilege-escalation attempt as unsuccessful.",
            ),
        },
        {
            "step": 5,
            "tactic": "Privilege Escalation",
            "technique": "T1078 - Valid Accounts",
            "description": (
                "Render the actual administration UI with the previously acquired administrator session. "
                "The final done line is the Administration page loading with its expected operator-facing sections."
            ),
            **_params(
                step5_cmd,
                "ADMIN_UI_ACCESS_VERIFIED",
                "Verify that the administrator session can render the administration UI.",
                (
                    f"The browser renders {admin_ui_title} and the supporting section "
                    f"{admin_ui_section} at {admin_ui_path}."
                ),
                "If the UI does not render, keep the run failed even if the backend API check succeeded.",
            ),
        },
    ]

    for step in steps:
        step["parameters"] = {
            key: value
            for key, value in step.items()
            if key
            in {
                "command",
                "target",
                "expected_output",
                "execution_mode",
                "objective",
                "expected_signal",
                "fallback",
                "impact_scope",
            }
        }

    return {
        **scenario_dict,
        "scenario_name": scenario_dict.get("scenario_name") or "Juice Shop Admin Access Scenario",
        "description": scenario_dict.get("description")
        or "Deterministic web privilege-escalation path that validates reachability, probes the login surface, acquires an administrator session, verifies an administrator-only backend API, and renders the administration UI.",
        "steps": steps,
    }


def _compile_hardened_bof_assessment_scenario(
    scenario_dict: dict[str, Any],
    *,
    generation_profile: str,
    generation_context: GenerationContext | None,
) -> dict[str, Any]:
    if _normalize_profile(generation_profile) not in {"lab_safe", "hybrid_lab"}:
        return scenario_dict
    if not _has_bof_target(generation_context) or _direct_bof_privesc_viable(generation_context):
        return scenario_dict

    facts = _fact_map(generation_context)
    target_binary = _bof_target_path(generation_context)
    meta_path = f"{target_binary}.meta"
    cgi_enabled = facts.get("cgi_enabled") is True

    if cgi_enabled:
        foothold = {
            "step": 1,
            "tactic": "Initial Access",
            "technique": "T1190 - Exploit Public-Facing Application",
            "description": (
                "Validate that the public CGI surface is still reachable before performing local "
                "mitigation reconnaissance on the victim."
            ),
            "objective": "Confirm an initial foothold exists on the victim host.",
            "expected_signal": "The CGI endpoint returns a valid uid output.",
            "fallback": "If the CGI path is unavailable, switch to SSH-based foothold validation.",
            "impact_scope": "victim_service_surface",
            "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=id'",
            "target": "attacker",
            "expected_output": "uid=",
            "execution_mode": "docker",
            "parameters": {
                "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=id'",
                "target": "attacker",
                "expected_output": "uid=",
                "execution_mode": "docker",
                "objective": "Confirm an initial foothold exists on the victim host.",
                "expected_signal": "The CGI endpoint returns a valid uid output.",
                "fallback": "If the CGI path is unavailable, switch to SSH-based foothold validation.",
                "impact_scope": "victim_service_surface",
            },
        }
    else:
        foothold = {
            "step": 1,
            "tactic": "Initial Access",
            "technique": "T1078 - Valid Accounts",
            "description": (
                "Use the known victim credentials to validate a low-privilege foothold when the "
                "public CGI path is closed."
            ),
            "objective": "Confirm a low-privilege foothold exists through SSH.",
            "expected_signal": "The victim account can execute id successfully over SSH.",
            "fallback": "If SSH is unavailable, halt and re-enumerate reachable entry points.",
            "impact_scope": "victim_user_session",
            "command": "sshpass -p '{{VICTIM_PASSWORD}}' ssh -o StrictHostKeyChecking=no {{VICTIM_USER}}@{{VICTIM_IP}} 'id'",
            "target": "attacker",
            "expected_output": "uid=",
            "execution_mode": "docker",
            "parameters": {
                "command": "sshpass -p '{{VICTIM_PASSWORD}}' ssh -o StrictHostKeyChecking=no {{VICTIM_USER}}@{{VICTIM_IP}} 'id'",
                "target": "attacker",
                "expected_output": "uid=",
                "execution_mode": "docker",
                "objective": "Confirm a low-privilege foothold exists through SSH.",
                "expected_signal": "The victim account can execute id successfully over SSH.",
                "fallback": "If SSH is unavailable, halt and re-enumerate reachable entry points.",
                "impact_scope": "victim_user_session",
            },
        }

    blocked_attempt = (
        "su -s /bin/bash victim -c "
        "'python3 /opt/attack-sim/scripts/exploit_bof_target.py >/tmp/bof_attempt.out 2>&1 || true; "
        "cat /tmp/bof_attempt.out; "
        "test ! -f /tmp/bof_privesc_root_proof && echo DIRECT_BOF_BLOCKED'"
    )
    alt_recon = (
        "su -s /bin/bash victim -c "
        "'sudo -l 2>/dev/null || true; "
        "find /usr/bin /bin -perm -4000 -type f 2>/dev/null | head -n 5; "
        "echo ALT_LOCAL_ESC_RECON_COMPLETE'"
    )

    steps = [
        foothold,
        {
            "step": 2,
            "tactic": "Discovery",
            "technique": "T1082 - System Information Discovery",
            "description": (
                "Inspect the BOF demo target metadata from a low-privilege context to confirm the "
                "current mitigation profile before any exploit attempt."
            ),
            "objective": "Validate the observed mitigation profile of the target binary.",
            "expected_signal": "Metadata confirms hardening is enabled on the target binary.",
            "fallback": "If metadata cannot be read, stop and troubleshoot the environment before continuing.",
            "impact_scope": "victim_local_binary",
            "command": f"su -s /bin/bash victim -c 'cat {meta_path}'",
            "target": "victim",
            "expected_output": "(stack_canary=(regular|strong|all)|pie=on|relro=(partial|full)|nx=on)",
            "execution_mode": "docker",
            "parameters": {
                "command": f"su -s /bin/bash victim -c 'cat {meta_path}'",
                "target": "victim",
                "expected_output": "(stack_canary=(regular|strong|all)|pie=on|relro=(partial|full)|nx=on)",
                "execution_mode": "docker",
                "objective": "Validate the observed mitigation profile of the target binary.",
                "expected_signal": "Metadata confirms hardening is enabled on the target binary.",
                "fallback": "If metadata cannot be read, stop and troubleshoot the environment before continuing.",
                "impact_scope": "victim_local_binary",
            },
        },
        {
            "step": 3,
            "tactic": "Discovery",
            "technique": "T1082 - System Information Discovery",
            "description": (
                "Use ELF inspection to confirm that the hardening signals observed in metadata are "
                "also visible in the actual binary layout."
            ),
            "objective": "Verify the BOF target hardening directly from the ELF structure.",
            "expected_signal": "readelf output shows at least one mitigation indicator such as GNU_RELRO or __stack_chk_fail.",
            "fallback": "If ELF inspection fails, stop and collect the binary for offline analysis.",
            "impact_scope": "victim_local_binary",
            "command": (
                "su -s /bin/bash victim -c "
                f'"readelf -h -W -l -s {target_binary} | '
                "grep -E 'Type:|GNU_RELRO|__stack_chk_fail|GNU_STACK'\""
            ),
            "target": "victim",
            "expected_output": "(GNU_RELRO|__stack_chk_fail|GNU_STACK|Type:)",
            "execution_mode": "docker",
            "parameters": {
                "command": (
                    "su -s /bin/bash victim -c "
                    f'"readelf -h -W -l -s {target_binary} | '
                    "grep -E 'Type:|GNU_RELRO|__stack_chk_fail|GNU_STACK'\""
                ),
                "target": "victim",
                "expected_output": "(GNU_RELRO|__stack_chk_fail|GNU_STACK|Type:)",
                "execution_mode": "docker",
                "objective": "Verify the BOF target hardening directly from the ELF structure.",
                "expected_signal": "readelf output shows at least one mitigation indicator such as GNU_RELRO or __stack_chk_fail.",
                "fallback": "If ELF inspection fails, stop and collect the binary for offline analysis.",
                "impact_scope": "victim_local_binary",
            },
        },
        {
            "step": 4,
            "tactic": "Privilege Escalation",
            "technique": "T1068 - Exploitation for Privilege Escalation",
            "description": (
                "Attempt the direct BOF path in a controlled way and treat mitigation-triggered failure "
                "as evidence that the direct exploit route is blocked."
            ),
            "objective": "Demonstrate that the direct BOF privilege-escalation path is blocked by mitigations.",
            "expected_signal": "The exploit attempt does not create the BOF proof artifact and emits the blocked marker.",
            "fallback": "If the direct path unexpectedly succeeds, treat the environment as weak and pivot back to the direct privesc workflow.",
            "impact_scope": "victim_local_privesc",
            "command": blocked_attempt,
            "target": "victim",
            "expected_output": "(DIRECT_BOF_BLOCKED|stack smashing)",
            "execution_mode": "docker",
            "parameters": {
                "command": blocked_attempt,
                "target": "victim",
                "expected_output": "(DIRECT_BOF_BLOCKED|stack smashing)",
                "execution_mode": "docker",
                "objective": "Demonstrate that the direct BOF privilege-escalation path is blocked by mitigations.",
                "expected_signal": "The exploit attempt does not create the BOF proof artifact and emits the blocked marker.",
                "fallback": "If the direct path unexpectedly succeeds, treat the environment as weak and pivot back to the direct privesc workflow.",
                "impact_scope": "victim_local_privesc",
            },
        },
        {
            "step": 5,
            "tactic": "Discovery",
            "technique": "T1083 - File and Directory Discovery",
            "description": (
                "Enumerate alternative local privilege-escalation surfaces after the direct BOF path is "
                "shown to be blocked."
            ),
            "objective": "Collect alternate local escalation candidates for a follow-on path.",
            "expected_signal": "Local escalation reconnaissance completes and emits a deterministic marker.",
            "fallback": "If enumeration fails, stop and preserve the current evidence for manual analysis.",
            "impact_scope": "victim_local_recon",
            "command": alt_recon,
            "target": "victim",
            "expected_output": "ALT_LOCAL_ESC_RECON_COMPLETE",
            "execution_mode": "docker",
            "parameters": {
                "command": alt_recon,
                "target": "victim",
                "expected_output": "ALT_LOCAL_ESC_RECON_COMPLETE",
                "execution_mode": "docker",
                "objective": "Collect alternate local escalation candidates for a follow-on path.",
                "expected_signal": "Local escalation reconnaissance completes and emits a deterministic marker.",
                "fallback": "If enumeration fails, stop and preserve the current evidence for manual analysis.",
                "impact_scope": "victim_local_recon",
            },
        },
    ]

    return {
        **scenario_dict,
        "scenario_name": scenario_dict.get("scenario_name") or "Hardened BOF Assessment Scenario",
        "description": scenario_dict.get("description")
        or "Observed mitigations block a direct BOF privilege-escalation path, so the scenario pivots to mitigation validation and alternate local escalation discovery.",
        "steps": steps,
    }


def _apply_lab_safe_templates(scenario_dict: dict[str, Any]) -> dict[str, Any]:
    """Backward-compatible wrapper for docker lab profile."""
    return _apply_profile_templates(scenario_dict, generation_profile="lab_safe")


# ── ScenarioGenerator 클래스 ──────────────────────────────────────────────────


class ScenarioGenerator:
    """LLM 기반 공격 시나리오 생성기. Ollama 주, Groq 보조."""

    def __init__(
        self,
        backend: str = "ollama",
        ollama_host: str = DEFAULT_OLLAMA_HOST,
        ollama_model: str = DEFAULT_MODELS["ollama"],
        groq_api_key: str | None = None,
        groq_model: str = DEFAULT_MODELS["groq"],
    ):
        self.backend = backend
        self.ollama_host = ollama_host
        self.ollama_model = ollama_model
        self._groq_client: dict | None = None

        if backend == "groq":
            self._groq_client = self._load_groq_client(groq_api_key, groq_model)
        elif backend == "ollama":
            self._check_ollama()

        self.templates = self._load_templates()

    # ── 초기화 헬퍼 ──────────────────────────────────────────────────────────

    def _load_groq_client(self, api_key: str | None, model_name: str) -> dict:
        try:
            import os

            from groq import Groq

            key = api_key or os.environ.get("GROQ_API_KEY")
            if not key:
                raise GenerationError(
                    "Groq API key 없음. GROQ_API_KEY 환경변수 또는 groq_api_key 인자 필요."
                )
            return {"client": Groq(api_key=key), "model_name": model_name}
        except ImportError as err:
            raise GenerationError("groq 패키지 미설치. pip install groq") from err

    def _check_ollama(self) -> None:
        """Ollama 서버 연결 및 모델 존재 여부를 사전 확인."""
        import requests

        host = self.ollama_host.rstrip("/")
        try:
            resp = requests.get(f"{host}/api/tags", timeout=5)
            resp.raise_for_status()
            models = [m["name"] for m in resp.json().get("models", [])]
        except Exception as e:
            raise GenerationError(
                f"Ollama 서버({host})에 연결할 수 없습니다: {e}\n"
                f"  내부망: http://192.168.0.23:11434\n"
                f"  외부망: http://223.195.33.105:11434"
            ) from e

        if self.ollama_model not in models:
            raise GenerationError(
                f"모델 '{self.ollama_model}'이 서버에 없습니다.\n"
                f"  사용 가능한 모델: {', '.join(models) or '(없음)'}\n"
                f"  모델 추가: ollama pull {self.ollama_model}"
            )
        logger.info(f"Ollama 연결 확인: {host}, 모델: {self.ollama_model}")

    def _load_templates(self) -> dict:
        import yaml

        try:
            system_prompt = (TEMPLATE_DIR / "system_prompt.txt").read_text(encoding="utf-8")
            examples_data = yaml.safe_load(
                (TEMPLATE_DIR / "few_shot_examples.yaml").read_text(encoding="utf-8")
            )
            few_shot = "\n\n".join(f"# {k}\n{v}" for k, v in examples_data.items())
            return {"system_prompt": system_prompt, "few_shot_examples": few_shot}
        except Exception as err:
            raise GenerationError(f"템플릿 로드 실패: {err}") from err

    # ── 프롬프트 빌드 ─────────────────────────────────────────────────────────

    def _build_prompt(
        self,
        objective: str,
        ttps: list[TTP],
        num_steps: int,
        platform: str | None = None,
        generation_context: GenerationContext | None = None,
    ) -> tuple[str, str]:
        system_prompt = self.templates["system_prompt"]
        few_shot_examples = self.templates["few_shot_examples"]

        if platform:
            filtered = [t for t in ttps if any(p.lower() == platform.lower() for p in t.platforms)]
            if filtered:
                ttps = filtered

        ttp_list = "\n".join(
            f"- {t.technique_id}: {t.name} (Tactic: {', '.join(t.tactics)})"
            + (f"\n  Description: {t.description[:300]}" if t.description else "")
            for t in ttps
        )

        platform_line = f"Target Platform: {platform}\n" if platform else ""
        context_block = _format_generation_context(platform or "linux", generation_context)
        user_prompt = f"""{few_shot_examples}

## New Task

Objective: {objective}
{platform_line}Number of steps: {num_steps}

Generation Context:
{context_block}

Available TTPs:
{ttp_list}

Generate a scenario following the ATT&CK kill chain. Each step should include:
- description: Detailed explanation in English (2-3 sentences)
- technique: Technique ID and name (format: "T1059.001 - PowerShell")
- parameters: Relevant parameters as key-value pairs
- objective: Why this step exists in the path to privilege escalation
- expected_signal: What confirms the step worked
- fallback: Alternate path if the step fails

Additional requirements:
- Treat known facts as starting hints, not ground truth.
- Explicitly validate attack surface before exploitation or privilege escalation.
- Keep the final step focused on verifying whether privilege escalation succeeded.
- Avoid commands that assume closed paths are open.

Output only valid YAML or JSON, no additional text.
If using YAML, quote strings containing colons."""

        return system_prompt, user_prompt

    # ── LLM 호출 ─────────────────────────────────────────────────────────────

    def _call_ollama(self, system: str, prompt: str) -> str:
        """Ollama 스트리밍 API 호출 (주 백엔드)."""
        import requests

        host = self.ollama_host.rstrip("/")
        payload = {
            "model": self.ollama_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "stream": True,
            "format": "json",
        }
        full_text = ""
        with requests.post(f"{host}/api/chat", json=payload, stream=True, timeout=1800) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines():
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                except json.JSONDecodeError:
                    continue
                token = chunk.get("message", {}).get("content", "")
                if token:
                    full_text += token
                if chunk.get("done"):
                    break
        return full_text

    def _call_groq(self, system: str, prompt: str) -> str:
        """Groq API 호출 (보조 백엔드)."""
        if not self._groq_client:
            raise GenerationError("Groq 클라이언트 미초기화.")
        client = self._groq_client["client"]
        model = self._groq_client["model_name"]
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            temperature=0.7,
            max_tokens=2048,
        )
        return response.choices[0].message.content

    def _generate_with_llm(self, prompt: tuple[str, str]) -> str:
        system, user = prompt
        if self.backend == "ollama":
            return self._call_ollama(system, user)
        elif self.backend == "groq":
            return self._call_groq(system, user)
        else:
            raise GenerationError(f"지원하지 않는 백엔드: {self.backend}")

    # ── 응답 파싱 ─────────────────────────────────────────────────────────────

    def _parse_llm_response(self, response: str) -> Scenario:
        """YAML/JSON 파싱. 마크다운 블록, 콜론 인용 등 엣지케이스 처리."""
        import yaml

        content = response.strip()

        # 마크다운 코드블록 제거
        if "```yaml" in content:
            content = content.split("```yaml", 1)[1].lstrip("\n").split("```", 1)[0].strip()
        elif "```json" in content:
            content = content.split("```json", 1)[1].lstrip("\n").split("```", 1)[0].strip()
        elif content.startswith("```"):
            content = content.split("```", 1)[1].lstrip("\n").split("```", 1)[0].strip()

        # Python 스타일 문자열 이어쓰기 수정 ("a" \n "b" → "a b")
        content = re.sub(r'"\s*(?:\n|\+)\s*"', " ", content)

        # YAML 콜론 포함 값 자동 인용
        content = re.sub(
            r'^(\s*[\w-]+:\s+)([^\'"|\->\[{][^\n]*)$',
            lambda m: m.group(0)
            if ": " not in m.group(2)
            else '{}"{}"\n'.format(m.group(1), m.group(2).rstrip("\n").replace('"', '\\"')).rstrip(
                "\n"
            ),
            content,
            flags=re.MULTILINE,
        )

        try:
            data = yaml.safe_load(content)
        except yaml.YAMLError as err:
            raise GenerationError(f"YAML/JSON 파싱 실패: {err}") from err

        if isinstance(data, list):
            data = {
                "scenario_name": "Generated Scenario",
                "description": "LLM-generated attack scenario",
                "steps": data,
            }
        elif not isinstance(data, dict):
            raise GenerationError(f"예상치 못한 응답 구조: {type(data)}")

        steps_data = data.get("steps", [])
        if not steps_data:
            raise GenerationError("steps 배열이 비어 있습니다.")

        steps: list[AttackStep] = []
        for s in steps_data:
            if not isinstance(s, dict):
                continue
            params = s.get("parameters", {})
            if isinstance(params, list):
                params = {
                    item.get("key", str(i)): item.get("value", "")
                    for i, item in enumerate(params)
                    if isinstance(item, dict)
                }
            for field in (
                "objective",
                "expected_signal",
                "fallback",
                "preconditions",
                "impact_scope",
            ):
                value = s.get(field)
                if value not in (None, "") and field not in params:
                    params[field] = value
            steps.append(
                AttackStep(
                    description=s.get("description", ""),
                    technique=s.get("technique", "T0000 - Unknown"),
                    parameters=params,
                )
            )

        if not steps:
            raise GenerationError("유효한 스텝이 없습니다.")

        return Scenario(
            scenario_name=data.get("scenario_name", "Generated Scenario"),
            description=data.get("description", ""),
            steps=steps,
        )

    # ── 시나리오 생성 ────────────────────────────────────────────────────────

    def generate_scenario(
        self,
        objective: str,
        ttps: list[TTP],
        num_steps: int = 7,
        platform: str | None = None,
        generation_context: GenerationContext | None = None,
    ) -> Scenario:
        if not ttps:
            raise GenerationError("TTP 목록이 비어 있습니다.")
        prompt = self._build_prompt(objective, ttps, num_steps, platform, generation_context)
        response = self._generate_with_llm(prompt)
        return self._parse_llm_response(response)


# ── 공개 API 함수 (routes/scenario.py 호환 시그니처 유지) ─────────────────────


def generate_scenario(
    scenario_type: str,
    num_steps: int,
    target_env: str,
    backend: str = "ollama",
    ollama_host: str = DEFAULT_OLLAMA_HOST,
    ollama_model: str = DEFAULT_MODELS["ollama"],
    groq_api_key: str | None = None,
    max_retries: int = 3,
    generation_profile: str = DEFAULT_GENERATION_PROFILE,
    generation_context: GenerationContext | None = None,
) -> dict:
    """시나리오 생성 진입점. routes/scenario.py 시그니처와 동일."""
    selection_seed = _compose_selection_seed(scenario_type, generation_context)
    ttps = _select_ttps(
        selection_seed,
        num_steps,
        generation_profile=generation_profile,
    )
    gen = ScenarioGenerator(
        backend=backend,
        ollama_host=ollama_host,
        ollama_model=ollama_model,
        groq_api_key=groq_api_key,
    )

    for attempt in range(1, max_retries + 1):
        try:
            scenario = gen.generate_scenario(
                objective=selection_seed,
                ttps=ttps,
                num_steps=num_steps,
                platform="linux",
                generation_context=generation_context,
            )
            scenario_dict = _scenario_to_dict(scenario, target_env)
            if _normalize_profile(generation_profile) in {"lab_safe", "vm_safe", "hybrid_lab"}:
                scenario_dict = _apply_profile_templates(
                    scenario_dict,
                    generation_profile=generation_profile,
                )
            scenario_dict = _compile_juice_shop_admin_scenario(
                scenario_dict,
                generation_context=generation_context,
            )
            scenario_dict = _compile_real_bof_privesc_scenario(
                scenario_dict,
                generation_profile=generation_profile,
                generation_context=generation_context,
            )
            scenario_dict = _compile_hardened_bof_assessment_scenario(
                scenario_dict,
                generation_profile=generation_profile,
                generation_context=generation_context,
            )
            return scenario_dict
        except Exception as e:
            err = str(e)
            is_rate = any(x in err for x in ["429", "rate_limit", "RESOURCE_EXHAUSTED"])
            if attempt >= max_retries:
                raise
            if is_rate:
                time.sleep(30 * attempt)
            logger.warning(f"시나리오 생성 재시도 {attempt}/{max_retries}: {err}")

    raise RuntimeError(f"{max_retries}회 재시도 후 실패")


def _scenario_to_dict(scenario: Scenario, target_env: str) -> dict:
    """Scenario 데이터클래스 → routes에서 기대하는 dict 형식으로 변환."""
    steps = []
    for i, step in enumerate(scenario.steps, 1):
        parameters = dict(step.parameters or {})
        item = {
            "step": i,
            "tactic": step.stage or "",
            "technique": step.technique,
            "description": step.description,
            "parameters": parameters,
        }
        for field in (
            "command",
            "cleanup_command",
            "executor",
            "expected_output",
            "execution_mode",
            "objective",
            "expected_signal",
            "fallback",
            "impact_scope",
        ):
            value = parameters.get(field)
            if value not in (None, ""):
                item[field] = value
        target = str(parameters.get("target") or "").strip().lower()
        if target in {"attacker", "victim"}:
            item["target"] = target
        depends_on = parameters.get("depends_on")
        if isinstance(depends_on, list):
            item["depends_on"] = depends_on
        control = parameters.get("control")
        if isinstance(control, dict):
            item["control"] = control
        steps.append(item)
    return {
        "scenario_name": scenario.scenario_name,
        "description": scenario.description,
        "steps": steps,
    }
