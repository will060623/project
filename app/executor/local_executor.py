"""
로컬 데모 실행기
Docker 없이 로컬 subprocess로 실행 (데모용)
- harmless 명령: 실제 실행
- risky/destructive: 명령어 출력만 (dry-run)
"""
import subprocess
import time
from typing import Generator

# 실제 실행을 허용하는 안전 등급
_RUNNABLE_SAFETY = {"harmless"}

# 실행 차단 패턴 (추가 안전장치)
_BLOCKED_PATTERNS = [
    "rm -rf", "mkfs", "dd if=", ":(){ :|:& };",
    "chmod 777 /", "> /dev/sda", "fork bomb",
    "shutdown", "reboot", "halt", "poweroff",
]


def _is_blocked(command: str) -> bool:
    cmd_lower = command.lower()
    return any(p in cmd_lower for p in _BLOCKED_PATTERNS)


def execute_playbook(playbook_ir: dict) -> Generator[dict, None, None]:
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

    results = []
    for step in steps:
        step_ref    = step.get("step_id", f"step-{step.get('step',0):02d}")
        technique_id= step.get("technique_id", "")
        command     = step.get("command", "")
        executor    = step.get("executor", "bash")
        safety      = step.get("control", {}).get("safety", "risky")
        timeout_sec = step.get("control", {}).get("timeout_sec", 30)
        on_fail     = step.get("control", {}).get("on_fail", "continue")

        yield {
            "type":     "step_start",
            "step_ref": step_ref,
            "technique_id": technique_id,
            "command":  command,
            "executor": executor,
            "safety":   safety,
        }

        t0 = time.time()

        # 실행 결정
        if not command or command.startswith("#"):
            status, stdout, stderr, exit_code = "skipped", "[SKIP] 수동 실행 필요", "", None

        elif safety not in _RUNNABLE_SAFETY or _is_blocked(command):
            # dry-run: 실제 실행하지 않음
            status   = "dry_run"
            stdout   = f"[DRY-RUN] 안전등급={safety}\n명령어: {command}"
            stderr   = ""
            exit_code= None

        else:
            # 실제 실행 (harmless only)
            try:
                if executor in ("bash", "sh"):
                    proc = subprocess.run(
                        ["bash", "-c", command],
                        capture_output=True, text=True, timeout=timeout_sec
                    )
                else:
                    proc = subprocess.run(
                        command, shell=True,
                        capture_output=True, text=True, timeout=timeout_sec
                    )
                exit_code = proc.returncode
                stdout    = proc.stdout[:2048]
                stderr    = proc.stderr[:512]
                status    = "success" if exit_code == 0 else "failure"

            except subprocess.TimeoutExpired:
                status, stdout, stderr, exit_code = "timeout", "", "타임아웃", -1
            except Exception as e:
                status, stdout, stderr, exit_code = "failure", "", str(e), -1

        duration_ms = int((time.time() - t0) * 1000)
        results.append({
            "step_ref":     step_ref,
            "technique_id": technique_id,
            "command":      command,
            "executor":     executor,
            "status":       status,
            "exit_code":    exit_code,
            "stdout":       stdout,
            "stderr":       stderr,
            "safety":       safety,
            "duration_ms":  duration_ms,
        })

        yield {
            "type":       "step_result",
            "step_ref":   step_ref,
            "technique_id": technique_id,
            "status":     status,
            "exit_code":  exit_code,
            "stdout":     stdout,
            "stderr":     stderr,
            "safety":     safety,
            "duration_ms": duration_ms,
        }

        # on_fail=stop 처리
        if status == "failure" and on_fail == "stop":
            yield {"type": "abort", "message": f"{step_ref} 실패로 실행 중단 (on_fail=stop)"}
            break

    # 요약
    success = sum(1 for r in results if r["status"] == "success")
    failure = sum(1 for r in results if r["status"] == "failure")
    skipped = sum(1 for r in results if r["status"] in ("skipped", "dry_run", "timeout"))

    summary = {"total": total, "success": success, "failure": failure, "skipped": skipped}
    yield {"type": "done", "summary": summary, "results": results}
