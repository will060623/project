#!/bin/bash
# Golden Image 빌드 스크립트
# Ubuntu 22.04 Cloud Image를 다운로드하고, cloud-init으로 프로비저닝한 Golden Image를 생성한다.
#
# 사용법:
#   cd execution-service/vm
#   chmod +x setup-golden-image.sh
#   ./setup-golden-image.sh
#
# 필요한 패키지:
#   sudo apt install qemu-system-x86 qemu-utils cloud-image-utils sshpass

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

CLOUD_IMAGE_URL="https://cloud-images.ubuntu.com/jammy/current/jammy-server-cloudimg-amd64.img"
CLOUD_IMAGE="jammy-server-cloudimg-amd64.img"
GOLDEN_IMAGE="victim-golden.qcow2"
SEED_ISO="seed.iso"
USER_DATA="user-data.yaml"
SSH_PORT=2222

echo "=== VM Golden Image 빌드 스크립트 ==="
echo ""

# 1. 필수 도구 확인
echo "[1/6] 필수 도구 확인..."
for cmd in qemu-system-x86_64 qemu-img cloud-localds sshpass; do
    if ! command -v "$cmd" &>/dev/null; then
        echo "ERROR: $cmd 이(가) 설치되지 않았습니다."
        echo "  sudo apt install qemu-system-x86 qemu-utils cloud-image-utils sshpass"
        exit 1
    fi
done

# KVM 접근 확인
if [ ! -r /dev/kvm ] || [ ! -w /dev/kvm ]; then
    echo "WARNING: /dev/kvm 접근 권한이 없습니다."
    echo "  sudo usermod -aG kvm $USER && newgrp kvm"
    echo "  KVM 없이 TCG 모드로 진행합니다 (부팅이 느립니다)."
    ACCEL="tcg"
else
    ACCEL="kvm:tcg"
    echo "  KVM 가속 사용 가능"
fi
echo ""

# 2. Ubuntu Cloud Image 다운로드
echo "[2/6] Ubuntu 22.04 Cloud Image 다운로드..."
if [ -f "$CLOUD_IMAGE" ]; then
    echo "  이미 존재함: $CLOUD_IMAGE ($(du -h "$CLOUD_IMAGE" | cut -f1))"
else
    echo "  다운로드 중: $CLOUD_IMAGE_URL"
    wget -q --show-progress -O "$CLOUD_IMAGE" "$CLOUD_IMAGE_URL"
    echo "  완료: $(du -h "$CLOUD_IMAGE" | cut -f1)"
fi
echo ""

# 3. seed.iso 생성 (cloud-init 데이터)
echo "[3/6] seed.iso 생성 (cloud-init)..."
if [ ! -f "$USER_DATA" ]; then
    echo "ERROR: $USER_DATA 파일이 없습니다."
    exit 1
fi
cloud-localds "$SEED_ISO" "$USER_DATA"
echo "  완료: $(du -h "$SEED_ISO" | cut -f1)"
echo ""

# 4. Golden Image 생성 (cloud image 복사)
echo "[4/6] Golden Image 생성..."
cp "$CLOUD_IMAGE" "$GOLDEN_IMAGE"
# 디스크 크기를 10GB로 확장 (커널 빌드 등에 필요)
qemu-img resize "$GOLDEN_IMAGE" 10G
echo "  완료: $(du -h "$GOLDEN_IMAGE" | cut -f1)"
echo ""

# 포트 충돌 확인
if ss -tlnp 2>/dev/null | grep -q ":${SSH_PORT} "; then
    echo "ERROR: 포트 ${SSH_PORT}이(가) 이미 사용 중입니다."
    echo "  ss -tlnp | grep :${SSH_PORT}"
    echo "  기존 QEMU 프로세스를 종료하거나 SSH_PORT를 변경하세요."
    exit 1
fi

# 5. VM 부팅 + cloud-init 프로비저닝
echo "[5/6] VM 부팅 + cloud-init 프로비저닝..."
echo "  cloud-init 완료까지 2-5분 소요됩니다."
echo "  SSH 접속 대기 중... (포트: $SSH_PORT)"
echo ""

# QEMU 백그라운드 실행 (콘솔 출력을 로그 파일로 리다이렉트)
QEMU_LOG="$SCRIPT_DIR/qemu-build.log"
qemu-system-x86_64 \
    -machine "q35,accel=$ACCEL" \
    -m 1024 \
    -smp 2 \
    -nographic \
    -drive "file=$GOLDEN_IMAGE,format=qcow2" \
    -drive "file=$SEED_ISO,format=raw,if=virtio" \
    -netdev "user,id=net0,hostfwd=tcp::${SSH_PORT}-:22" \
    -device "virtio-net-pci,netdev=net0" \
    -pidfile /tmp/qemu-golden-build.pid \
    > "$QEMU_LOG" 2>&1 &

QEMU_PID=$!

# QEMU 정리 trap — 에러로 스크립트가 중단되어도 QEMU를 종료
cleanup_qemu() {
    if [ -n "${QEMU_PID:-}" ] && kill -0 "$QEMU_PID" 2>/dev/null; then
        echo "  QEMU 프로세스 정리 중 (PID: $QEMU_PID)..."
        kill "$QEMU_PID" 2>/dev/null || true
        wait "$QEMU_PID" 2>/dev/null || true
    fi
}
trap cleanup_qemu EXIT

echo "  QEMU PID: $QEMU_PID"
echo "  콘솔 로그: $QEMU_LOG"

# SSH 대기 (최대 5분)
echo "  SSH 대기 중..."
MAX_WAIT=300
ELAPSED=0
while [ $ELAPSED -lt $MAX_WAIT ]; do
    if sshpass -p "password123" ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=5 \
        -p "$SSH_PORT" victim@127.0.0.1 "echo SSH_OK" 2>/dev/null | grep -q "SSH_OK"; then
        echo "  SSH 접속 성공! (${ELAPSED}초 경과)"
        break
    fi
    sleep 5
    ELAPSED=$((ELAPSED + 5))
    echo "  ... ${ELAPSED}초 경과"
done

if [ $ELAPSED -ge $MAX_WAIT ]; then
    echo "ERROR: SSH 접속 시간 초과 (${MAX_WAIT}초)"
    kill "$QEMU_PID" 2>/dev/null || true
    exit 1
fi

# cloud-init 완료 대기
echo "  cloud-init 완료 대기 중..."
MAX_CLOUD_WAIT=180
CLOUD_ELAPSED=0
while [ $CLOUD_ELAPSED -lt $MAX_CLOUD_WAIT ]; do
    if sshpass -p "password123" ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=5 \
        -p "$SSH_PORT" victim@127.0.0.1 \
        "test -f /var/lib/cloud/instance/boot-finished && echo DONE" 2>/dev/null | grep -q "DONE"; then
        echo "  cloud-init 완료! (추가 ${CLOUD_ELAPSED}초)"
        break
    fi
    sleep 10
    CLOUD_ELAPSED=$((CLOUD_ELAPSED + 10))
    echo "  ... cloud-init 진행 중 (${CLOUD_ELAPSED}초)"
done

if [ $CLOUD_ELAPSED -ge $MAX_CLOUD_WAIT ]; then
    echo "ERROR: cloud-init 완료 시간 초과 (${MAX_CLOUD_WAIT}초)"
    echo "  로그 확인: $QEMU_LOG"
    kill "$QEMU_PID" 2>/dev/null || true
    exit 1
fi

# 커널 모듈 빌드 확인
echo "  커널 모듈 빌드 확인..."
sshpass -p "password123" ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
    -p "$SSH_PORT" victim@127.0.0.1 \
    "ls -la /opt/modules/hello.ko 2>/dev/null && echo 'KERNEL_MODULE_OK' || echo 'KERNEL_MODULE_MISSING'" 2>/dev/null

# VM 종료
echo ""
echo "[6/6] VM 종료 + 정리..."
sshpass -p "password123" ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
    -p "$SSH_PORT" victim@127.0.0.1 "sudo shutdown -h now" 2>/dev/null || true

# QEMU 종료 대기
sleep 5
if kill -0 "$QEMU_PID" 2>/dev/null; then
    kill "$QEMU_PID" 2>/dev/null || true
    wait "$QEMU_PID" 2>/dev/null || true
fi

# seed.iso 정보는 Golden Image에 이미 반영되었으므로 삭제 가능
# (재빌드 시 다시 생성)

echo ""
echo "=== Golden Image 빌드 완료 ==="
echo "  파일: $SCRIPT_DIR/$GOLDEN_IMAGE"
echo "  크기: $(du -h "$GOLDEN_IMAGE" | cut -f1)"
echo ""
echo "테스트:"
echo "  # overlay 생성"
echo "  qemu-img create -f qcow2 -b $SCRIPT_DIR/$GOLDEN_IMAGE -F qcow2 overlays/test-overlay.qcow2"
echo ""
echo "  # overlay로 VM 부팅"
echo "  qemu-system-x86_64 -machine q35,accel=$ACCEL -m 512 -smp 2 -nographic \\"
echo "    -drive file=overlays/test-overlay.qcow2,format=qcow2 \\"
echo "    -netdev user,id=net0,hostfwd=tcp::${SSH_PORT}-:22 \\"
echo "    -device virtio-net-pci,netdev=net0"
