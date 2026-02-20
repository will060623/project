#!/bin/bash
# ============================================================
# Attacker Container Entrypoint
# 
# 사용법:
#   1) 명령어 직접 실행:  docker run attacker <command>
#   2) 스크립트 실행:     docker run -v script.sh:/attack/run.sh attacker /attack/run.sh
#   3) 대화형:           docker run -it attacker /bin/bash
# ============================================================

set -e

echo "[*] Attack Simulator - Attacker Container"
echo "[*] Started at: $(date -u '+%Y-%m-%d %H:%M:%S UTC')"
echo "[*] Hostname: $(hostname)"
echo "[*] IP: $(hostname -I 2>/dev/null || echo 'unknown')"
echo "---"

# 인자가 있으면 해당 명령 실행, 없으면 대기
if [ $# -gt 0 ]; then
    echo "[*] Executing: $@"
    exec "$@"
else
    echo "[*] No command specified. Waiting..."
    # 오케스트레이터가 docker exec로 명령을 보낼 수 있도록 대기
    tail -f /dev/null
fi
