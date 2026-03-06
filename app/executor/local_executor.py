"""
로컬 데모 실행기
Docker 없이 로컬 subprocess로 실행 (데모용)
- harmless 명령: 실제 실행
- risky/destructive: dry-run 또는 blocked 처리
- depends_on / expected_output / cleanup_command 의미론 지원
"""

from __future__ import annotations

import re
import subprocess
import time
from collections.abc import Generator
from typing import Any

# 실제 실행을 허용하는 안전 등급
_RUNNABLE_SAFETY = {"harmless"}

# 실행 차단 패턴 (추가 안전장치)
_BLOCKED_PATTERNS = [
    "rm -rf",
    "mkfs",
    "dd if=",
    ":(){ :|:& };",
    "chmod 777 /",
    "> /dev/sda",
    "fork bomb",
    "shutdown",
    "reboot",
    "halt",
    "poweroff",
]


def _is_blocked(command: str) -> bool:
    cmd_lower = command.lower()
    return any(p in cmd_lower for p in _BLOCKED_PATTERNS)


def _run_subprocess(
    *,
    command: str,
    executor: str,
    timeout_sec: int,
) -> tuple[str, str, str, int | None]:
    """Run shell command and return (status, stdout, stderr, exit_code)."""
    try:
        if executor in ("bash", "sh"):
            proc = subprocess.run(
                ["bash", "-c", command],
                capture_output=True,
                text=True,
                timeout=timeout_sec,
            )
        else:
            proc = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
            )
        exit_code = proc.returncode
        stdout = proc.stdout[:2048]
        stderr = proc.stderr[:512]
        status = "success" if exit_code == 0 else "failure"
        return status, stdout, stderr, exit_code
    except subprocess.TimeoutExpired:
        return "timeout", "", "타임아웃", -1
    except Exception as exc:  # pragma: no cover - subprocess edge guard
        return "failure", "", str(exc), -1


def execute_playbook(
    playbook_ir: dict[str, Any],
) -> Generator[dict[str, Any], None, None]:
    """
    플레이북 각 스텝을 순서대로 실행하고 결과를 yield.
    각 이벤트: {type, step_ref, technique_id, status, stdout, stderr, duration_ms, ...}
    """
    steps = playbook_ir.get("steps", [])
    total = len(steps)

    yield {
        "type": "start",
        "message": f"플레이북 실행 시작: {playbook_ir.get('playbook_name','?')} ({total}스텝)",
        "total_steps": total,
    }

    results: list[dict[str, Any]] = []
    status_by_step: dict[str, str] = {}

    for step in steps:
        step_ref = step.get("step_id", f"step-{step.get('step', 0):02d}")
        technique_id = step.get("technique_id", "")
        command = step.get("command", "")
        cleanup_command = step.get("cleanup_command") or ""
        executor = step.get("executor", "bash")
        expected_output = step.get("expected_output")

        control = step.get("control", {}) or {}
        safety = str(control.get("safety", "risky")).lower()
        timeout_sec = int(control.get("timeout_sec", 30) or 30)
        timeout_sec = max(1, min(timeout_sec, 3600))
        on_fail = str(control.get("on_fail", "continue")).strip().lower()
        on_fail = "stop" if on_fail == "stop" else "continue"

        depends_on_raw = step.get("depends_on", []) or []
        depends_on = [str(dep).strip() for dep in depends_on_raw if str(dep).strip()]
        unmet_dependencies = [dep for dep in depends_on if status_by_step.get(dep) != "success"]

        yield {
            "type": "step_start",
            "step_ref": step_ref,
            "technique_id": technique_id,
            "command": command,
            "executor": executor,
            "safety": safety,
            "depends_on": depends_on,
        }

        t0 = time.time()

        if unmet_dependencies:
            status = "skipped_dependency"
            stdout = ""
            stderr = f"[SKIP] 선행 step 미충족: {', '.join(unmet_dependencies)}"
            exit_code = None
        elif not command or command.startswith("#"):
            status = "skipped"
            stdout = "[SKIP] 수동 실행 필요"
            stderr = ""
            exit_code = None
        elif safety == "blocked" or _is_blocked(command):
            status = "blocked"
            stdout = ""
            stderr = f"[BLOCKED] 정책상 차단됨: {command}"
            exit_code = None
        elif safety not in _RUNNABLE_SAFETY:
            status = "dry_run"
            stdout = f"[DRY-RUN] 안전등급={safety}\n명령어: {command}"
            stderr = ""
            exit_code = None
        else:
            status, stdout, stderr, exit_code = _run_subprocess(
                command=command,
                executor=executor,
                timeout_sec=timeout_sec,
            )

            if status == "success" and expected_output:
                try:
                    if re.search(str(expected_output), stdout) is None:
                        status = "failure"
                        stderr = (
                            f"{stderr}\n[ASSERT] expected_output 미매칭: {expected_output}"
                            if stderr
                            else f"[ASSERT] expected_output 미매칭: {expected_output}"
                        )
                except re.error as exc:
                    status = "failure"
                    stderr = (
                        f"{stderr}\n[ASSERT] expected_output 정규식 오류: {exc}"
                        if stderr
                        else f"[ASSERT] expected_output 정규식 오류: {exc}"
                    )

            if cleanup_command:
                cleanup_t0 = time.time()
                cleanup_status, cleanup_stdout, cleanup_stderr, cleanup_exit_code = _run_subprocess(
                    command=cleanup_command,
                    executor=executor,
                    timeout_sec=min(30, timeout_sec),
                )
                cleanup_duration_ms = int((time.time() - cleanup_t0) * 1000)
                yield {
                    "type": "cleanup_result",
                    "step_ref": step_ref,
                    "technique_id": technique_id,
                    "command": cleanup_command,
                    "status": cleanup_status,
                    "exit_code": cleanup_exit_code,
                    "stdout": cleanup_stdout,
                    "stderr": cleanup_stderr,
                    "duration_ms": cleanup_duration_ms,
                }

                if cleanup_status != "success":
                    if status == "success":
                        status = "failure"
                    cleanup_note = f"[CLEANUP {cleanup_status}] {cleanup_stderr or cleanup_stdout}"
                    stderr = f"{stderr}\n{cleanup_note}" if stderr else cleanup_note

        duration_ms = int((time.time() - t0) * 1000)
        result_row = {
            "step_ref": step_ref,
            "technique_id": technique_id,
            "command": command,
            "executor": executor,
            "status": status,
            "exit_code": exit_code,
            "stdout": stdout,
            "stderr": stderr,
            "safety": safety,
            "duration_ms": duration_ms,
            "depends_on": depends_on,
        }
        results.append(result_row)
        status_by_step[step_ref] = status

        yield {
            "type": "step_result",
            "step_ref": step_ref,
            "technique_id": technique_id,
            "command": command,
            "executor": executor,
            "status": status,
            "exit_code": exit_code,
            "stdout": stdout,
            "stderr": stderr,
            "safety": safety,
            "duration_ms": duration_ms,
        }

        if status in {"failure", "timeout", "blocked"} and on_fail == "stop":
            yield {
                "type": "abort",
                "message": f"{step_ref} 실패로 실행 중단 (on_fail=stop)",
            }
            break

    success = sum(1 for r in results if r["status"] == "success")
    failure = sum(1 for r in results if r["status"] in {"failure", "timeout", "blocked"})
    dry_run = sum(1 for r in results if r["status"] == "dry_run")
    skipped = sum(1 for r in results if r["status"] in {"skipped", "skipped_dependency"})

    summary = {
        "total": total,
        "success": success,
        "failure": failure,
        "dry_run": dry_run,
        "skipped": skipped,
    }
    yield {"type": "done", "summary": summary, "results": results}
