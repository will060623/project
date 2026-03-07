#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VM_DIR="$ROOT_DIR/vm"
OVERLAY_DIR="$VM_DIR/overlays"
EVIDENCE_DIR="$ROOT_DIR/data/evidence/week7"
READINESS_SCRIPT="$ROOT_DIR/scripts/check_vm_week7_readiness.sh"

SSH_USER="${SSH_USER:-victim}"
SSH_PASS="${SSH_PASS:-password123}"
SSH_PORT="${SSH_PORT:-2222}"
SSH_HOST="${SSH_HOST:-127.0.0.1}"
MAX_BOOT_WAIT="${MAX_BOOT_WAIT:-120}"
KEEP_OVERLAY="${KEEP_OVERLAY:-0}"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
RUN_ID="week7-${STAMP}"

READINESS_LOG="$EVIDENCE_DIR/${RUN_ID}-readiness.log"
QEMU_IMG_LOG="$EVIDENCE_DIR/${RUN_ID}-qemu-img.log"
QEMU_LOG="$EVIDENCE_DIR/${RUN_ID}-qemu.log"
SSH_LOG="$EVIDENCE_DIR/${RUN_ID}-ssh.log"
SUMMARY_JSON="$EVIDENCE_DIR/${RUN_ID}-summary.json"
PIDFILE="/tmp/qemu-${RUN_ID}.pid"
OVERLAY_PATH="$OVERLAY_DIR/overlay-${RUN_ID}.qcow2"

QEMU_PID=""
SSH_READY=false
BOOT_SECONDS=-1
BOOT_LT_15S=false
INSMOD_OK=false
DMESG_OK=false
OVERALL=false
ACCEL_MODE="tcg"
QEMU_EXIT_CODE=""

ok() {
  printf '[OK]   %s\n' "$1"
}

warn() {
  printf '[WARN] %s\n' "$1"
}

fail() {
  printf '[FAIL] %s\n' "$1"
}

require_cmd() {
  local cmd="$1"
  if ! command -v "$cmd" >/dev/null 2>&1; then
    fail "필수 명령 누락: $cmd"
    exit 1
  fi
}

json_bool() {
  if [[ "$1" == "true" ]]; then
    echo "true"
  else
    echo "false"
  fi
}

cleanup() {
  set +e

  if [[ -n "$QEMU_PID" ]] && kill -0 "$QEMU_PID" 2>/dev/null; then
    sshpass -p "$SSH_PASS" ssh \
      -T \
      -o StrictHostKeyChecking=no \
      -o UserKnownHostsFile=/dev/null \
      -o RequestTTY=no \
      -o ConnectTimeout=3 \
      -p "$SSH_PORT" \
      "$SSH_USER@${SSH_HOST}" \
      "sudo shutdown -h now" >>"$SSH_LOG" 2>&1 || true

    for _ in $(seq 1 15); do
      if ! kill -0 "$QEMU_PID" 2>/dev/null; then
        break
      fi
      sleep 1
    done
  fi

  if [[ -n "$QEMU_PID" ]] && kill -0 "$QEMU_PID" 2>/dev/null; then
    kill "$QEMU_PID" 2>/dev/null || true
    wait "$QEMU_PID" 2>/dev/null || true
  fi

  rm -f "$PIDFILE"

  if [[ "$KEEP_OVERLAY" == "1" ]]; then
    warn "overlay 유지: $OVERLAY_PATH"
  else
    rm -f "$OVERLAY_PATH"
  fi
}

write_summary() {
  local kvm_access=false
  if [[ -r /dev/kvm && -w /dev/kvm ]]; then
    kvm_access=true
  fi

  cat >"$SUMMARY_JSON" <<EOF
{
  "run_id": "${RUN_ID}",
  "generated_at_utc": "${STAMP}",
  "vm": {
    "golden_image": "${VM_DIR}/victim-golden.qcow2",
    "overlay_path": "${OVERLAY_PATH}",
    "accel_mode": "${ACCEL_MODE}",
    "ssh_host": "${SSH_HOST}",
    "ssh_port": ${SSH_PORT}
  },
  "checks": {
    "dev_kvm_access": $(json_bool "$kvm_access"),
    "ssh_ready": $(json_bool "$SSH_READY"),
    "boot_seconds": ${BOOT_SECONDS},
    "boot_lt_15s": $(json_bool "$BOOT_LT_15S"),
    "insmod_hello_ko": $(json_bool "$INSMOD_OK"),
    "dmesg_signature": $(json_bool "$DMESG_OK")
  },
  "runtime": {
    "qemu_exit_code": "${QEMU_EXIT_CODE}"
  },
  "artifacts": {
    "readiness_log": "${READINESS_LOG}",
    "qemu_img_log": "${QEMU_IMG_LOG}",
    "qemu_log": "${QEMU_LOG}",
    "ssh_log": "${SSH_LOG}"
  },
  "overall_pass": $(json_bool "$OVERALL")
}
EOF
}

main() {
  mkdir -p "$EVIDENCE_DIR" "$OVERLAY_DIR"
  trap cleanup EXIT

  require_cmd qemu-system-x86_64
  require_cmd qemu-img
  require_cmd sshpass
  require_cmd ssh
  require_cmd grep
  require_cmd ss

  if [[ ! -f "$READINESS_SCRIPT" ]]; then
    fail "readiness 스크립트를 찾을 수 없음: $READINESS_SCRIPT"
    exit 1
  fi

  if [[ ! -f "$VM_DIR/victim-golden.qcow2" ]]; then
    fail "Golden image 누락: $VM_DIR/victim-golden.qcow2"
    exit 1
  fi

  echo "=== Week 7 VM Evidence Collection ==="
  echo "run_id: $RUN_ID"
  echo "evidence_dir: $EVIDENCE_DIR"
  echo

  if ss -tln | grep -q ":${SSH_PORT}\\b"; then
    fail "SSH 포트가 이미 사용 중: $SSH_PORT"
    exit 1
  fi

  echo "[1/5] readiness 점검"
  if bash "$READINESS_SCRIPT" | tee "$READINESS_LOG"; then
    ok "readiness 통과"
  else
    fail "readiness 실패"
    write_summary
    exit 1
  fi
  echo

  echo "[2/5] overlay 생성"
  qemu-img create -f qcow2 -b "$VM_DIR/victim-golden.qcow2" -F qcow2 "$OVERLAY_PATH" \
    >"$QEMU_IMG_LOG" 2>&1
  ok "overlay 생성: $OVERLAY_PATH"
  echo

  if [[ -r /dev/kvm && -w /dev/kvm ]]; then
    ACCEL_MODE="kvm:tcg"
  else
    ACCEL_MODE="tcg"
  fi

  echo "[3/5] QEMU 부팅 + SSH 대기"
  BOOT_START="$(date +%s)"
  qemu-system-x86_64 \
    -machine "q35,accel=${ACCEL_MODE}" \
    -m 512 \
    -smp 2 \
    -nographic \
    -drive "file=${OVERLAY_PATH},format=qcow2" \
    -netdev "user,id=net0,restrict=on,hostfwd=tcp:${SSH_HOST}:${SSH_PORT}-:22" \
    -device "virtio-net-pci,netdev=net0" \
    -pidfile "$PIDFILE" \
    >"$QEMU_LOG" 2>&1 &
  QEMU_PID=$!

  for _ in $(seq 1 "$MAX_BOOT_WAIT"); do
    if ! kill -0 "$QEMU_PID" 2>/dev/null; then
      set +e
      wait "$QEMU_PID"
      QEMU_EXIT_CODE="$?"
      set -e
      fail "QEMU가 SSH 준비 전 종료됨 (exit=${QEMU_EXIT_CODE})"
      write_summary
      exit 1
    fi

    set +e
    sshpass -p "$SSH_PASS" ssh \
      -T \
      -o StrictHostKeyChecking=no \
      -o UserKnownHostsFile=/dev/null \
      -o RequestTTY=no \
      -o ConnectTimeout=3 \
      -p "$SSH_PORT" \
      "$SSH_USER@${SSH_HOST}" \
      "echo SSH_READY" >>"$SSH_LOG" 2>&1
    rc=$?
    set -e
    if [[ $rc -eq 0 ]]; then
      BOOT_END="$(date +%s)"
      BOOT_SECONDS=$((BOOT_END - BOOT_START))
      SSH_READY=true
      if [[ "$BOOT_SECONDS" -lt 15 ]]; then
        BOOT_LT_15S=true
      fi
      break
    fi
    sleep 1
  done

  if [[ "$SSH_READY" == "true" ]]; then
    ok "SSH 준비 완료 (${BOOT_SECONDS}s)"
  else
    fail "SSH 준비 시간 초과 (${MAX_BOOT_WAIT}s)"
    write_summary
    exit 1
  fi
  echo

  echo "[4/5] insmod hello.ko 검증"
  set +e
  INSMOD_OUT="$(sshpass -p "$SSH_PASS" ssh \
    -T \
    -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null \
    -o RequestTTY=no \
    -o ConnectTimeout=5 \
    -p "$SSH_PORT" \
    "$SSH_USER@${SSH_HOST}" \
    "sudo insmod /opt/modules/hello.ko && lsmod | grep '^hello\\b'" 2>&1)"
  INSMOD_RC=$?
  set -e
  {
    echo "[insmod]"
    echo "$INSMOD_OUT"
    echo "rc=$INSMOD_RC"
  } >>"$SSH_LOG"

  if [[ $INSMOD_RC -eq 0 ]] && echo "$INSMOD_OUT" | grep -q '^hello'; then
    INSMOD_OK=true
    ok "insmod + lsmod 확인"
  else
    fail "insmod 검증 실패"
  fi

  set +e
  DMESG_OUT="$(sshpass -p "$SSH_PASS" ssh \
    -T \
    -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null \
    -o RequestTTY=no \
    -o ConnectTimeout=5 \
    -p "$SSH_PORT" \
    "$SSH_USER@${SSH_HOST}" \
    "sudo dmesg | tail -n 200 | grep 'simulated rootkit install' | tail -n 1" 2>&1)"
  DMESG_RC=$?
  set -e
  {
    echo "[dmesg]"
    echo "$DMESG_OUT"
    echo "rc=$DMESG_RC"
  } >>"$SSH_LOG"

  if [[ $DMESG_RC -eq 0 ]] && echo "$DMESG_OUT" | grep -q 'simulated rootkit install'; then
    DMESG_OK=true
    ok "dmesg 시그니처 확인"
  else
    fail "dmesg 시그니처 확인 실패"
  fi
  echo

  # 흔적 정리
  sshpass -p "$SSH_PASS" ssh \
    -T \
    -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null \
    -o RequestTTY=no \
    -o ConnectTimeout=5 \
    -p "$SSH_PORT" \
    "$SSH_USER@${SSH_HOST}" \
    "sudo rmmod hello >/dev/null 2>&1 || true" >>"$SSH_LOG" 2>&1 || true

  if [[ "$SSH_READY" == "true" && "$BOOT_LT_15S" == "true" && "$INSMOD_OK" == "true" && "$DMESG_OK" == "true" ]]; then
    OVERALL=true
  fi

  write_summary

  echo "[5/5] 요약"
  if [[ "$OVERALL" == "true" ]]; then
    ok "Week7 증적 수집 PASS"
  else
    fail "Week7 증적 수집 FAIL"
  fi
  echo "summary: $SUMMARY_JSON"
  echo "qemu_log: $QEMU_LOG"
  echo "ssh_log: $SSH_LOG"
}

main "$@"
