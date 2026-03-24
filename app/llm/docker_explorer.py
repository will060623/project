"""LLM-guided, read-only Docker exploration."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

PROMPT_TEMPLATE = Path(__file__).parent / "prompts" / "docker_exploration_prompt.txt"

EXPLORER_SYSTEM_PROMPT = (
    "You are a careful Docker reconnaissance agent. "
    "Use only the allowed read-only actions and output valid JSON only."
)

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*([\s\S]+?)```")
_MAX_TRANSCRIPT_ITEMS = 12
_MAX_OUTPUT_CHARS = 6000
_MAX_PATH_LENGTH = 240
_ALLOWED_ACTIONS = {
    "list_containers",
    "inspect_container",
    "list_files",
    "read_file",
    "stat_path",
    "list_processes",
    "list_listening_ports",
    "list_mounts",
    "finalize",
}


def _parse_json(raw: str) -> dict[str, Any]:
    raw = raw.strip()
    match = _JSON_BLOCK_RE.search(raw)
    if match:
        raw = match.group(1).strip()
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Docker exploration response must be a JSON object")
    return data


def _load_prompt() -> str:
    return PROMPT_TEMPLATE.read_text(encoding="utf-8")


def _render_prompt(template: str, **values: Any) -> str:
    rendered = template
    for key, value in values.items():
        if isinstance(value, str):
            replacement = value
        else:
            replacement = json.dumps(value, ensure_ascii=False, indent=2)
        rendered = rendered.replace(f"{{{{{key}}}}}", replacement)
    return rendered


def _run_command(args: list[str], timeout: int = 10) -> dict[str, Any]:
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        return {"ok": False, "returncode": 127, "stdout": "", "stderr": str(exc)}
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "returncode": 124,
            "stdout": "",
            "stderr": f"command timed out after {timeout}s",
        }
    except Exception as exc:  # pragma: no cover - defensive
        return {"ok": False, "returncode": 1, "stdout": "", "stderr": str(exc)}

    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "stdout": proc.stdout[:_MAX_OUTPUT_CHARS].strip(),
        "stderr": proc.stderr[:2000].strip(),
    }


def _sanitize_path(path: str) -> str:
    if not isinstance(path, str) or not path.startswith("/"):
        raise ValueError("path must be an absolute path")
    if len(path) > _MAX_PATH_LENGTH:
        raise ValueError("path too long")
    normalized = path.replace("//", "/")
    if ".." in normalized.split("/"):
        raise ValueError("path traversal is not allowed")
    return normalized


def _parse_container_names(stdout: str) -> list[str]:
    names: list[str] = []
    for raw_line in stdout.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        name = payload.get("Names")
        if name:
            names.append(name)
    return names


def _compact_inspect_payload(stdout: str) -> dict[str, Any]:
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError:
        return {"raw": stdout[:_MAX_OUTPUT_CHARS]}

    if not isinstance(payload, list) or not payload:
        return {"raw": stdout[:_MAX_OUTPUT_CHARS]}

    item = payload[0]
    network_settings = item.get("NetworkSettings", {}) or {}
    return {
        "name": (item.get("Name") or "").lstrip("/"),
        "image": item.get("Config", {}).get("Image", ""),
        "env": (item.get("Config", {}).get("Env") or [])[:20],
        "entrypoint": item.get("Config", {}).get("Entrypoint") or [],
        "cmd": item.get("Config", {}).get("Cmd") or [],
        "working_dir": item.get("Config", {}).get("WorkingDir") or "",
        "user": item.get("Config", {}).get("User") or "",
        "privileged": item.get("HostConfig", {}).get("Privileged", False),
        "readonly_rootfs": item.get("HostConfig", {}).get("ReadonlyRootfs", False),
        "network_mode": item.get("HostConfig", {}).get("NetworkMode", ""),
        "cap_add": item.get("HostConfig", {}).get("CapAdd") or [],
        "mounts": [
            {
                "source": mount.get("Source", ""),
                "destination": mount.get("Destination", ""),
                "rw": mount.get("RW", False),
            }
            for mount in (item.get("Mounts", []) or [])[:10]
        ],
        "networks": sorted((network_settings.get("Networks", {}) or {}).keys()),
        "ports": network_settings.get("Ports") or {},
    }


def _exec_in_container(target: str, command: list[str], timeout: int = 10) -> dict[str, Any]:
    return _run_command(["docker", "exec", target, *command], timeout=timeout)


def _validate_target(action: dict[str, Any], known_containers: list[str]) -> str:
    target = action.get("target", "")
    if not isinstance(target, str) or not target:
        raise ValueError("target is required")
    if known_containers and target not in known_containers:
        raise ValueError(f"unknown target container: {target}")
    return target


def _execute_action(action: dict[str, Any], known_containers: list[str]) -> dict[str, Any]:
    action_name = action.get("action")
    if action_name not in _ALLOWED_ACTIONS:
        raise ValueError(f"unsupported action: {action_name}")

    if action_name == "list_containers":
        result = _run_command(["docker", "ps", "-a", "--format", "{{json .}}"])
        if result["ok"]:
            result["containers"] = _parse_container_names(result["stdout"])
        return result

    if action_name == "inspect_container":
        target = _validate_target(action, known_containers)
        result = _run_command(["docker", "inspect", target])
        if result["ok"]:
            result["inspect"] = _compact_inspect_payload(result["stdout"])
        return result

    if action_name == "list_files":
        target = _validate_target(action, known_containers)
        path = _sanitize_path(action.get("path", ""))
        max_depth = int(action.get("max_depth", 2))
        max_depth = max(1, min(max_depth, 5))
        return _exec_in_container(
            target,
            ["find", path, "-maxdepth", str(max_depth), "-printf", "%y %M %u %g %s %p\n"],
        )

    if action_name == "read_file":
        target = _validate_target(action, known_containers)
        path = _sanitize_path(action.get("path", ""))
        return _exec_in_container(target, ["head", "-n", "200", path])

    if action_name == "stat_path":
        target = _validate_target(action, known_containers)
        path = _sanitize_path(action.get("path", ""))
        return _exec_in_container(
            target,
            ["stat", "-c", "%F|%a|%U|%G|%s|%n", path],
        )

    if action_name == "list_processes":
        target = _validate_target(action, known_containers)
        return _exec_in_container(target, ["ps", "aux"], timeout=15)

    if action_name == "list_listening_ports":
        target = _validate_target(action, known_containers)
        return _exec_in_container(
            target,
            ["sh", "-lc", "ss -lntup 2>/dev/null || netstat -lntup 2>/dev/null"],
            timeout=15,
        )

    if action_name == "list_mounts":
        target = _validate_target(action, known_containers)
        return _exec_in_container(target, ["mount"], timeout=15)

    if action_name == "finalize":
        findings = action.get("findings", {})
        if not isinstance(findings, dict):
            raise ValueError("finalize requires findings object")
        return {"ok": True, "finalized": True, "findings": findings}

    raise ValueError(f"unhandled action: {action_name}")


def explore_docker_with_llm(
    llm_call: Callable[[str, str], str],
    target_env: str,
    environment_profile: str,
    max_turns: int = 8,
) -> dict[str, Any]:
    """Let the LLM drive a bounded, read-only Docker reconnaissance loop."""
    if shutil.which("docker") is None:
        return {
            "available": False,
            "reason": "docker CLI is not available on the host",
            "transcript": [],
            "findings": {},
        }

    template = _load_prompt()
    transcript: list[dict[str, Any]] = []
    known_containers: list[str] = []

    for turn in range(1, max_turns + 1):
        prompt = _render_prompt(
            template,
            target_env=target_env,
            environment_profile=environment_profile,
            transcript=transcript[-_MAX_TRANSCRIPT_ITEMS:],
        )
        raw = llm_call(EXPLORER_SYSTEM_PROMPT, prompt)
        action = _parse_json(raw)

        try:
            observation = _execute_action(action, known_containers)
        except Exception as exc:
            observation = {
                "ok": False,
                "returncode": 1,
                "stdout": "",
                "stderr": str(exc),
            }

        if action.get("action") == "list_containers" and observation.get("ok"):
            known_containers = observation.get("containers", [])

        transcript.append(
            {
                "turn": turn,
                "action": action,
                "observation": observation,
            }
        )

        if action.get("action") == "finalize":
            return {
                "available": True,
                "completed": True,
                "known_containers": known_containers,
                "transcript": transcript,
                "findings": observation.get("findings", {}),
            }

    final_prompt = _render_prompt(
        template,
        target_env=target_env,
        environment_profile=environment_profile,
        transcript=transcript[-_MAX_TRANSCRIPT_ITEMS:]
        + [{"turn": "final", "instruction": "No more actions allowed. Finalize now."}],
    )
    final_raw = llm_call(EXPLORER_SYSTEM_PROMPT, final_prompt)
    final_action = _parse_json(final_raw)
    final_observation = _execute_action(final_action, known_containers)
    transcript.append(
        {
            "turn": "final",
            "action": final_action,
            "observation": final_observation,
        }
    )
    return {
        "available": True,
        "completed": final_action.get("action") == "finalize",
        "known_containers": known_containers,
        "transcript": transcript,
        "findings": final_observation.get("findings", {}),
    }
