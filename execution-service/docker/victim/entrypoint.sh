#!/bin/bash
# ============================================================
# Victim Container Entrypoint
# 취약한 서비스들을 시작하고 로깅 활성화
# ============================================================

set -e

echo "[*] Attack Simulator - Victim Container"
echo "[*] Started at: $(date -u '+%Y-%m-%d %H:%M:%S UTC')"
echo "[*] Hostname: $(hostname)"
echo "[*] IP: $(hostname -I 2>/dev/null || echo 'unknown')"
echo "---"

PROFILE="${ATTACK_SIM_ENV_PROFILE:-docker_vulnerable}"
echo "[+] Applying victim profile: ${PROFILE}"
case "$PROFILE" in
  docker_vulnerable)
    /opt/attack-sim/profiles/vulnerable.sh
    BOF_NX="off"
    BOF_STACK_CANARY="off"
    BOF_PIE="off"
    BOF_RELRO="off"
    ;;
  docker_defended)
    /opt/attack-sim/profiles/defended.sh
    BOF_NX="on"
    BOF_STACK_CANARY="strong"
    BOF_PIE="on"
    BOF_RELRO="full"
    ;;
  *)
    echo "[-] Unknown victim profile: ${PROFILE}" >&2
    exit 1
    ;;
esac

echo "[+] Building BOF demo target..."
/opt/attack-sim/scripts/build_bof_target.sh \
  "$BOF_NX" \
  "$BOF_STACK_CANARY" \
  "$BOF_PIE" \
  "$BOF_RELRO"

# SSH 서버 시작
echo "[+] Starting SSH server..."
/usr/sbin/sshd

# Apache 웹 서버 시작 (profile script가 CGI on/off를 결정)
echo "[+] Starting Apache HTTP server..."
apachectl start

# FTP 서버 시작 (간단 모드)
echo "[+] Starting vsftpd..."
service vsftpd start 2>/dev/null || echo "[-] vsftpd failed to start (non-critical)"

# 로그 수집 시작 (공격 탐지용)
echo "[+] Starting log collection..."
rsyslogd 2>/dev/null || true

# 로컬 권한상승 데모용 BOF 서비스 시작
echo "[+] Starting local BOF privilege-escalation demo service..."
python3 /opt/attack-sim/scripts/bof_privesc_service.py \
  >/var/log/attack-sim/bof_service.log 2>&1 &

echo "============================================"
echo "[*] Victim services running:"
echo "    - SSH    : port 22"
echo "    - HTTP   : port 80"
echo "    - FTP    : port 21"
echo "[*] Accounts:"
echo "    - victim:password123"
echo "    - root:toor"
echo "============================================"
echo "[*] Waiting for attacks..."

# 컨테이너 유지 + 로그 출력
tail -f /var/log/auth.log /var/log/apache2/access.log 2>/dev/null || tail -f /dev/null
