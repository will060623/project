#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EVIDENCE_DIR="$ROOT_DIR/data/evidence/week7"
PLAYBOOK_PATH="$ROOT_DIR/data/playbooks/vm_kernel_rootkit_t1014.yaml"
READINESS_SCRIPT="$ROOT_DIR/scripts/check_vm_week7_readiness.sh"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
RUN_ID="t1014-${STAMP}"
READINESS_LOG="$EVIDENCE_DIR/${RUN_ID}-readiness.log"
RESULT_JSON="$EVIDENCE_DIR/${RUN_ID}-result.json"
SUMMARY_JSON="$EVIDENCE_DIR/${RUN_ID}-summary.json"

echo "=== T1014 Playbook Evidence Collection ==="
echo "run_id: $RUN_ID"
echo "playbook: $PLAYBOOK_PATH"
echo

mkdir -p "$EVIDENCE_DIR"

if [[ ! -f "$PLAYBOOK_PATH" ]]; then
  echo "[FAIL] Playbook 파일 없음: $PLAYBOOK_PATH"
  exit 1
fi

echo "[1/3] VM readiness 점검"
bash "$READINESS_SCRIPT" | tee "$READINESS_LOG"
echo

echo "[2/3] T1014 Playbook 실행"
python3 - "$ROOT_DIR" "$PLAYBOOK_PATH" "$RESULT_JSON" <<'PY'
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
playbook_path = Path(sys.argv[2])
result_path = Path(sys.argv[3])

sys.path.insert(0, str(root / "src"))
sys.path.insert(0, str(root.parent))

from orchestrator.execution_orchestrator import ExecutionOrchestrator
from shared.models import ExecuteRequest, ExecutionOptions

orchestrator = ExecutionOrchestrator()
playbook = orchestrator.load_playbook_from_yaml(str(playbook_path))
request = ExecuteRequest(
    playbook=playbook,
    options=ExecutionOptions(timeout=240, cleanup=True),
)
result = orchestrator.execute(request)
result_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
print(result.status.value)
PY
echo "result: $RESULT_JSON"
echo

echo "[3/3] 요약 생성"
python3 - "$RUN_ID" "$STAMP" "$PLAYBOOK_PATH" "$RESULT_JSON" "$READINESS_LOG" "$SUMMARY_JSON" <<'PY'
import json
import re
import sys
from pathlib import Path

run_id = sys.argv[1]
stamp = sys.argv[2]
playbook_path = sys.argv[3]
result_path = Path(sys.argv[4])
readiness_log = sys.argv[5]
summary_path = Path(sys.argv[6])

result = json.loads(result_path.read_text(encoding="utf-8"))
steps = result.get("steps", [])
all_success = all(step.get("status") == "success" for step in steps)
all_vm = all(step.get("execution_mode") == "vm" for step in steps)
step_count_is_4 = len(steps) == 4

kernel_step_ok = step_count_is_4 and bool(re.search(r"\d+\.\d+\.\d+", steps[0].get("output", "")))
insmod_step_ok = step_count_is_4 and "hello" in steps[1].get("output", "")
dmesg_step_ok = step_count_is_4 and "simulated rootkit install" in steps[2].get("output", "")
cleanup_step_ok = step_count_is_4 and "MODULE_REMOVED" in steps[3].get("output", "")

summary = {
    "run_id": run_id,
    "generated_at_utc": stamp,
    "playbook": playbook_path,
    "checks": {
        "execution_status_success": result.get("status") == "success",
        "all_steps_success": all_success,
        "all_steps_vm": all_vm,
        "step_count_is_4": step_count_is_4,
        "kernel_version_checked": kernel_step_ok,
        "insmod_lsmod_checked": insmod_step_ok,
        "dmesg_signature_checked": dmesg_step_ok,
        "cleanup_checked": cleanup_step_ok,
    },
    "artifacts": {
        "result_json": str(result_path),
        "readiness_log": readiness_log,
    },
}
summary["overall_pass"] = all(summary["checks"].values())
summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False, indent=2))
PY

if python3 - "$SUMMARY_JSON" <<'PY'
import json
import sys
summary = json.loads(open(sys.argv[1], encoding="utf-8").read())
sys.exit(0 if summary.get("overall_pass") else 1)
PY
then
  echo "[OK]   T1014 Playbook 증적 수집 PASS"
  echo "summary: $SUMMARY_JSON"
else
  echo "[FAIL] T1014 Playbook 증적 수집 FAIL"
  echo "summary: $SUMMARY_JSON"
  exit 1
fi
