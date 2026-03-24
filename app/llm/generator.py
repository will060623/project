"""
LLM 시나리오 생성기 - API 연동용
원본: LLM/generator.py에서 핵심 함수만 추출 (CLI 제거)
"""
import json
import re
import time
import random
from pathlib import Path
from typing import Any

from llm.docker_explorer import explore_docker_with_llm

BASE_DIR    = Path(__file__).parent
LOOKUP_FILE = BASE_DIR / "linux_attack_lookup.json"
EXAMPLES    = [BASE_DIR / f"scenario_0{i}.json" for i in range(1, 6)]
PROMPT_TEMPLATE_DIR = BASE_DIR / "prompts"
ENVIRONMENT_ANALYSIS_PROMPT_FILE = PROMPT_TEMPLATE_DIR / "environment_analysis_prompt.txt"
LOG_ANALYSIS_PROMPT_FILE = PROMPT_TEMPLATE_DIR / "log_analysis_prompt.txt"
ATTACK_SCENARIO_PROMPT_FILE = PROMPT_TEMPLATE_DIR / "attack_scenario_creation_prompt.txt"

DEFAULT_MODELS = {
    "ollama":    "qwen3.5:9b",
}
DEFAULT_OLLAMA_HOST = "http://223.195.58.36:11434"

TACTIC_KEYWORDS: dict[str, list[str]] = {
    "Initial Access":        ["initial", "access", "entry", "exploit", "phish",
                               "brute", "spray", "ssh", "web", "supply chain"],
    "Execution":             ["exec", "shell", "command", "script", "run",
                               "payload", "code", "invoke"],
    "Persistence":           ["persist", "backdoor", "maintain", "cron", "boot",
                               "apt", "long", "startup", "service", "module"],
    "Privilege Escalation":  ["privilege", "escalat", "root", "sudo", "suid",
                               "kernel", "container", "escape"],
    "Defense Evasion":       ["evasion", "evade", "stealth", "bypass", "rootkit",
                               "hide", "log", "obfuscat", "living"],
    "Credential Access":     ["credential", "password", "hash", "key", "auth",
                               "dump", "steal", "secret", "token"],
    "Discovery":             ["discover", "recon", "enum", "scan", "survey",
                               "map", "network", "host"],
    "Lateral Movement":      ["lateral", "pivot", "move", "spread", "remote"],
    "Collection":            ["collect", "gather", "data", "archive", "keylog"],
    "Command and Control":   ["c2", "command", "control", "beacon", "tunnel",
                               "covert", "proxy", "implant"],
    "Exfiltration":          ["exfil", "steal", "leak", "transfer", "dns"],
    "Impact":                ["ransomware", "impact", "encrypt", "destroy",
                               "wipe", "disrupt", "denial"],
}
BASE_TACTICS = ["Initial Access", "Persistence", "Defense Evasion"]

SYSTEM_PROMPT = (
    "You are a senior red team operator and cyber range planner. "
    "Follow the provided instructions exactly and output only valid JSON."
)


def retrieve_techniques(scenario_type: str, num_steps: int,
                        candidates_per_step: int = 5,
                        max_total: int | None = None) -> list[dict]:
    """RAG: 시나리오 유형 키워드로 관련 기법 선별."""
    with open(LOOKUP_FILE, encoding="utf-8") as f:
        data = json.load(f)

    by_tactic: dict[str, list[dict]] = {}
    for tid, info in data["by_id"].items():
        tactics = [t["name"] for t in info.get("tactics", [])]
        entry   = {"id": tid, "name": info["name"], "tactics": tactics}
        for tac in tactics:
            by_tactic.setdefault(tac, []).append(entry)

    s      = scenario_type.lower()
    scores = {tac: sum(1 for kw in kws if kw in s)
              for tac, kws in TACTIC_KEYWORDS.items()}
    ranked = sorted(scores, key=lambda t: scores[t], reverse=True)

    target: list[str] = list(BASE_TACTICS)
    for t in ranked:
        if t not in target:
            target.append(t)
        if len(target) >= num_steps + 2:
            break

    seen:   set[str]   = set()
    result: list[dict] = []
    for tac in target:
        pool = by_tactic.get(tac, [])
        for entry in random.sample(pool, min(candidates_per_step, len(pool))):
            if entry["id"] not in seen:
                seen.add(entry["id"])
                result.append(entry)

    random.shuffle(result)
    if max_total is not None:
        result = result[:max_total]
    return result


def load_one_example() -> dict | None:
    for path in EXAMPLES:
        if path.exists():
            with open(path, encoding="utf-8") as f:
                return json.load(f)
    return None


def _prompt_value(value: Any) -> str:
    if value is None:
        return "{}"
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, indent=2)


def _load_prompt_template(path: Path) -> str:
    if not path.exists():
        raise FileNotFoundError(f"프롬프트 템플릿을 찾을 수 없습니다: {path}")
    return path.read_text(encoding="utf-8")


def _render_prompt(template: str, **values: Any) -> str:
    rendered = template
    for key, value in values.items():
        rendered = rendered.replace(f"{{{{{key}}}}}", _prompt_value(value))
    return rendered


def build_environment_analysis_prompt(
    docker_exploration: dict[str, Any],
) -> str:
    template = _load_prompt_template(ENVIRONMENT_ANALYSIS_PROMPT_FILE)
    return _render_prompt(
        template,
        docker_exploration=docker_exploration,
    )


def build_log_analysis_prompt(execution_log: dict[str, Any] | None) -> str:
    template = _load_prompt_template(LOG_ANALYSIS_PROMPT_FILE)
    return _render_prompt(
        template,
        execution_log=execution_log or {
            "has_previous_execution": False,
            "message": "No previous execution log available.",
        },
    )


def _empty_log_analysis() -> dict[str, Any]:
    return {
        "execution_overview": {
            "status": "initial",
            "summary": "No previous execution log available for this scenario.",
        },
        "successful_findings": [],
        "failed_attempts": [],
        "blocked_paths": [],
        "validated_facts": [],
        "next_focus": [
            "Create the initial privilege escalation scenario from the environment assessment."
        ],
    }


def build_attack_scenario_prompt(
    environment_assessment: dict[str, Any],
    log_analysis: dict[str, Any],
    techniques: list[dict],
    num_steps: int,
    target_env: str,
    example: dict | None,
) -> str:
    template = _load_prompt_template(ATTACK_SCENARIO_PROMPT_FILE)
    prompt = _render_prompt(
        template,
        environment_assessment=environment_assessment,
        log_analysis=log_analysis,
    )
    tech_str = json.dumps(techniques, ensure_ascii=False, indent=2)
    ex_block = json.dumps(example, ensure_ascii=False, indent=2) if example else "{}"
    prompt += f"""

Additional generation constraints:
- Target environment: {target_env}
- Number of steps: exactly {num_steps}
- Use ONLY techniques from the available technique list below.
- Prefer a coherent privilege escalation path over disconnected steps.
- If a step requires concrete command hints, place them in parameters.

Available MITRE ATT&CK Techniques (Linux):
{tech_str}

Reference output example:
{ex_block}
"""
    return prompt


def _parse_json(raw: str) -> dict:
    raw   = raw.strip()
    match = re.search(r"```(?:json)?\s*([\s\S]+?)```", raw)
    if match:
        raw = match.group(1).strip()
    return json.loads(raw)


def _validate(result: dict) -> None:
    missing = {"scenario_name", "description", "steps"} - result.keys()
    if missing:
        raise ValueError(f"필수 키 누락: {missing}")
    if not isinstance(result["steps"], list) or not result["steps"]:
        raise ValueError("steps 배열이 비어 있습니다.")


def _validate_environment_assessment(result: dict) -> None:
    required = {
        "environment_summary",
        "scenario_constraints",
    }
    missing = required - result.keys()
    if missing:
        raise ValueError(f"환경분석 결과 필수 키 누락: {missing}")
    if not isinstance(result.get("observed_files"), list):
        result["observed_files"] = []
    if not isinstance(result.get("suspected_vulnerabilities"), list):
        result["suspected_vulnerabilities"] = []


def _validate_log_analysis(result: dict) -> None:
    required = {
        "execution_overview",
        "successful_findings",
        "failed_attempts",
        "blocked_paths",
        "validated_facts",
        "next_focus",
    }
    missing = required - result.keys()
    if missing:
        raise ValueError(f"로그분석 결과 필수 키 누락: {missing}")


def _normalize_steps(result: dict, default_steps: int) -> dict:
    normalized_steps = []
    for index, raw_step in enumerate(result.get("steps", []), start=1):
        if not isinstance(raw_step, dict):
            continue
        parameters = raw_step.get("parameters", {})
        if not isinstance(parameters, dict):
            parameters = {}
        technique = raw_step.get("technique") or "T1059.004 - Unix Shell"
        if isinstance(technique, dict):
            technique = technique.get("id") or technique.get("name") or "T1059.004 - Unix Shell"

        normalized_step = {
            "step": raw_step.get("step", index),
            "phase": raw_step.get("phase", "recon" if index == 1 else "privilege_escalation"),
            "objective": raw_step.get("objective", "Advance toward privilege escalation"),
            "description": raw_step.get("description", ""),
            "technique": technique,
            "target": raw_step.get("target", "victim"),
            "expected_signal": raw_step.get("expected_signal", ""),
            "fallback": raw_step.get("fallback", "Collect additional local evidence and continue enumeration."),
            "impact_scope": raw_step.get("impact_scope", "local"),
            "reasoning_link": raw_step.get("reasoning_link", ""),
            "uses_prior_log_context": raw_step.get("uses_prior_log_context", []),
            "parameters": parameters,
        }
        normalized_steps.append(normalized_step)

    if not normalized_steps:
        raise ValueError("유효한 step이 없습니다.")

    normalized_steps[-1]["phase"] = "post_validation"
    normalized_steps[-1]["objective"] = (
        normalized_steps[-1].get("objective")
        or "Validate privilege escalation success"
    )
    if not normalized_steps[-1].get("expected_signal"):
        normalized_steps[-1]["expected_signal"] = "Evidence of elevated privileges such as uid=0, root group membership, or successful privileged command execution"

    result["steps"] = normalized_steps[:default_steps]
    result["goal"] = "privilege_escalation"
    return result


def _validate_scenario(result: dict) -> None:
    _validate(result)
    if result.get("goal") not in (None, "privilege_escalation"):
        raise ValueError("goal은 privilege_escalation이어야 합니다.")
    for index, step in enumerate(result["steps"], start=1):
        required_step_keys = {"objective", "expected_signal", "fallback", "impact_scope"}
        missing = [key for key in required_step_keys if not step.get(key)]
        if missing:
            raise ValueError(f"{index}번 step 메타데이터 누락: {missing}")


def _call_ollama(model: str, system: str, prompt: str,
                 host: str = DEFAULT_OLLAMA_HOST) -> str:
    """Ollama API 스트리밍 호출."""
    import requests
    host    = host.rstrip("/")
    payload = {
        "model":    model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user",   "content": prompt},
        ],
        "stream": True,
        "format": "json",
    }
    full_text = ""
    with requests.post(f"{host}/api/chat", json=payload,
                       stream=True, timeout=1800) as resp:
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


def _call_llm(
    backend: str,
    system: str,
    prompt: str,
    ollama_host: str,
    ollama_model: str,
) -> str:
    if backend == "ollama":
        return _call_ollama(ollama_model, system, prompt, host=ollama_host)
    raise ValueError(f"지원하지 않는 백엔드: {backend}")


def generate_scenario(
    attack_hint: str | None,
    num_steps: int,
    target_env: str,
    backend: str = "ollama",
    ollama_host: str = DEFAULT_OLLAMA_HOST,
    ollama_model: str = DEFAULT_MODELS["ollama"],
    environment_profile: str = "docker_vulnerable",
    environment_facts: list[str] | dict[str, Any] | None = None,
    execution_log: dict[str, Any] | None = None,
    max_retries: int = 3,
) -> dict:
    """시나리오 생성 메인 함수. 성공 시 dict 반환."""
    environment_facts = environment_facts or []
    docker_exploration = explore_docker_with_llm(
        llm_call=lambda system, prompt: _call_llm(
            backend=backend,
            system=system,
            prompt=prompt,
            ollama_host=ollama_host,
            ollama_model=ollama_model,
        ),
        target_env=target_env,
        environment_profile=environment_profile,
    )

    example = None
    max_techs = 15

    for attempt in range(1, max_retries + 1):
        techniques = retrieve_techniques(
            f"{attack_hint or ''} privilege escalation {environment_profile} {target_env}",
            num_steps,
            max_total=max_techs,
        )
        environment_prompt = build_environment_analysis_prompt(
            docker_exploration=docker_exploration,
        )

        try:
            env_raw = _call_llm(
                backend=backend,
                system=SYSTEM_PROMPT,
                prompt=environment_prompt,
                ollama_host=ollama_host,
                ollama_model=ollama_model,
            )
            environment_assessment = _parse_json(env_raw)
            _validate_environment_assessment(environment_assessment)

            if execution_log:
                log_prompt = build_log_analysis_prompt(execution_log)
                log_raw = _call_llm(
                    backend=backend,
                    system=SYSTEM_PROMPT,
                    prompt=log_prompt,
                    ollama_host=ollama_host,
                    ollama_model=ollama_model,
                )
                log_analysis = _parse_json(log_raw)
                _validate_log_analysis(log_analysis)
            else:
                log_analysis = _empty_log_analysis()

            scenario_prompt = build_attack_scenario_prompt(
                environment_assessment=environment_assessment,
                log_analysis=log_analysis,
                techniques=techniques,
                num_steps=num_steps,
                target_env=target_env,
                example=example,
            )
            raw = _call_llm(
                backend=backend,
                system=SYSTEM_PROMPT,
                prompt=scenario_prompt,
                ollama_host=ollama_host,
                ollama_model=ollama_model,
            )

            result = _parse_json(raw)
            result = _normalize_steps(result, num_steps)
            result["environment_assessment"] = environment_assessment
            result["log_analysis"] = log_analysis
            result["environment_profile"] = environment_profile
            result["docker_exploration"] = docker_exploration
            result["goal"] = "privilege_escalation"
            _validate_scenario(result)
            return result

        except Exception as e:
            err = str(e)
            is_rate = any(x in err for x in ["429", "rate_limit", "RESOURCE_EXHAUSTED"])
            if is_rate and attempt < max_retries:
                time.sleep(30 * attempt)
            elif attempt >= max_retries:
                raise
            # 다른 에러는 즉시 재시도

    raise RuntimeError(f"{max_retries}회 재시도 후 실패")
