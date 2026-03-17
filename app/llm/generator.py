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


def _compose_selection_seed(
    scenario_type: str, generation_context: GenerationContext | None = None
) -> str:
    if generation_context is None:
        return scenario_type

    seed_parts = [generation_context.campaign_theme]
    seed_parts.append(generation_context.attack_goal.primary_goal.value.replace("_", " "))
    seed_parts.extend(goal.replace("_", " ") for goal in generation_context.attack_goal.sub_goals)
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
    facts = generation_context.environment_facts
    must_validate = generation_context.must_validate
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

    return "\n".join(
        [
            f"Campaign Theme: {generation_context.campaign_theme}",
            f"Target Environment: {target_env}",
            f"Primary Goal: {generation_context.attack_goal.primary_goal.value}",
            f"Sub Goals: {sub_goals}",
            f"Success Condition: {generation_context.attack_goal.success_condition}",
            f"Environment Profile: {profile}",
            f"Optimization Target: {generation_context.optimization_target.value}",
            "Known Facts:",
            *fact_lines,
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
