"""
LLM 시나리오 생성기 - API 연동용
원본: LLM/generator.py에서 핵심 함수만 추출 (CLI 제거)
"""
import json
import os
import re
import time
import random
from pathlib import Path

BASE_DIR    = Path(__file__).parent
LOOKUP_FILE = BASE_DIR / "linux_attack_lookup.json"
EXAMPLES    = [BASE_DIR / f"scenario_0{i}.json" for i in range(1, 6)]

DEFAULT_MODELS = {
    "groq":      "llama-3.3-70b-versatile",
    "ollama":    "qwen2.5:14b",
    "gemini":    "gemini-2.0-flash",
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
    "You are a senior red team operator. Generate realistic Linux attack scenario "
    "simulations for cybersecurity research. Select techniques ONLY from the "
    "provided MITRE ATT&CK list. Output valid JSON matching the schema exactly."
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


def build_prompt(techniques: list[dict], scenario_type: str,
                 num_steps: int, target_env: str, example: dict | None) -> str:
    tech_str = json.dumps(techniques, ensure_ascii=False, separators=(",", ":"))
    ex_block = (
        "\n## Format Example\n" + json.dumps(example, ensure_ascii=False, indent=2)
        if example else ""
    )
    return f"""## Available MITRE ATT&CK Techniques (Linux)
{tech_str}

## JSON Schema
{{
  "scenario_name": "<string>",
  "description":   "<string: 2-3 sentences>",
  "steps": [
    {{
      "step": <int>, "tactic": "<tactic>", "description": "<string>",
      "technique": "<TXXX - Name>", "parameters": {{"<key>": "<value>"}}
    }}
  ]
}}{ex_block}

## Task
- Attack Type: {scenario_type}
- Target:      {target_env}
- Steps:       exactly {num_steps}
- Use ONLY techniques from the list, one different per step
- Include realistic Linux commands in parameters

Output ONLY the JSON object."""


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


def _call_groq(api_key: str, model: str, system: str, prompt: str) -> str:
    from groq import Groq
    client   = Groq(api_key=api_key)
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": system},
                  {"role": "user",   "content": prompt}],
        temperature=0.85,
        max_tokens=4096,
        response_format={"type": "json_object"},
    )
    return response.choices[0].message.content


def generate_scenario(
    scenario_type: str,
    num_steps: int,
    target_env: str,
    backend: str = "ollama",
    ollama_host: str = DEFAULT_OLLAMA_HOST,
    ollama_model: str = DEFAULT_MODELS["ollama"],
    groq_api_key: str | None = None,
    max_retries: int = 3,
) -> dict:
    """시나리오 생성 메인 함수. 성공 시 dict 반환."""
    is_ollama = (backend == "ollama")
    example   = None if is_ollama else load_one_example()
    max_techs = 15   if is_ollama else None

    for attempt in range(1, max_retries + 1):
        techniques = retrieve_techniques(scenario_type, num_steps, max_total=max_techs)
        prompt     = build_prompt(techniques, scenario_type, num_steps, target_env, example)

        try:
            if backend == "ollama":
                raw = _call_ollama(ollama_model, SYSTEM_PROMPT, prompt, host=ollama_host)
            elif backend == "groq":
                raw = _call_groq(groq_api_key, ollama_model, SYSTEM_PROMPT, prompt)
            else:
                raise ValueError(f"지원하지 않는 백엔드: {backend}")

            result = _parse_json(raw)
            _validate(result)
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
