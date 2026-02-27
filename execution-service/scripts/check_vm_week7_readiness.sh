#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VM_DIR="$ROOT_DIR/vm"

ok() {
  printf '[OK]   %s\n' "$1"
}

warn() {
  printf '[WARN] %s\n' "$1"
}

fail_count=0

check_exists() {
  local path="$1"
  local label="$2"
  if [[ -e "$path" ]]; then
    ok "$label: $path"
  else
    warn "$label 누락: $path"
    fail_count=$((fail_count + 1))
  fi
}

check_cmd() {
  local cmd="$1"
  local label="$2"
  if command -v "$cmd" >/dev/null 2>&1; then
    ok "$label: $(command -v "$cmd")"
  else
    warn "$label 미설치: $cmd"
    fail_count=$((fail_count + 1))
  fi
}

echo "=== Week 7 VM Readiness Check ==="
echo "workspace: $ROOT_DIR"
echo

# 1) KVM 디바이스
if [[ -e /dev/kvm ]]; then
  perms="$(ls -l /dev/kvm | awk '{print $1, $3 ":" $4}')"
  ok "/dev/kvm 존재 ($perms)"
  if [[ -r /dev/kvm && -w /dev/kvm ]]; then
    ok "/dev/kvm 읽기/쓰기 접근 가능"
  else
    warn "/dev/kvm 읽기/쓰기 접근 불가 (권한/그룹 재확인 필요)"
    fail_count=$((fail_count + 1))
  fi
else
  warn "/dev/kvm 없음"
  fail_count=$((fail_count + 1))
fi

# 2) 사용자 그룹
if id -nG "$USER" | tr ' ' '\n' | grep -q '^kvm$'; then
  ok "현재 사용자($USER)가 kvm 그룹에 포함됨"
else
  warn "현재 사용자($USER)가 kvm 그룹에 없음"
  fail_count=$((fail_count + 1))
fi

# 3) 필수 바이너리
check_cmd qemu-system-x86_64 "QEMU 시스템 바이너리"
check_cmd qemu-img "qemu-img 바이너리"
check_cmd cloud-localds "cloud-init seed 생성 바이너리"

# 4) VM 자산
check_exists "$VM_DIR/user-data.yaml" "cloud-init user-data"
check_exists "$VM_DIR/victim-golden.qcow2" "Golden image"

if [[ -d "$VM_DIR/overlays" ]]; then
  ok "overlay 디렉토리 존재: $VM_DIR/overlays"
else
  warn "overlay 디렉토리 없음: $VM_DIR/overlays"
  fail_count=$((fail_count + 1))
fi

# 5) KVM 가속 스모크 테스트 (존재/그룹 체크의 false positive 방지)
if command -v timeout >/dev/null 2>&1 && command -v qemu-system-x86_64 >/dev/null 2>&1; then
  smoke_log="$(mktemp)"
  set +e
  timeout 2 qemu-system-x86_64 \
    -machine accel=kvm \
    -display none \
    -nographic \
    -nodefaults \
    -S \
    -monitor none \
    -serial none >"$smoke_log" 2>&1
  rc=$?
  set -e

  if [[ "$rc" -eq 124 ]]; then
    ok "KVM 가속 스모크 테스트 통과 (qemu 시작 확인)"
  else
    warn "KVM 가속 스모크 테스트 실패 (rc=$rc)"
    tail -n 2 "$smoke_log" | sed 's/^/[WARN] /'
    fail_count=$((fail_count + 1))
  fi
  rm -f "$smoke_log"
else
  warn "timeout/qemu-system-x86_64 명령 누락으로 KVM 스모크 테스트 생략"
  fail_count=$((fail_count + 1))
fi

echo
if [[ "$fail_count" -eq 0 ]]; then
  echo "RESULT: READY (Week 7 실환경 점검 통과)"
else
  echo "RESULT: NOT READY (미충족 항목: $fail_count)"
fi

exit "$fail_count"
