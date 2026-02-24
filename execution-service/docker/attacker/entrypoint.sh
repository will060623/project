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

# C2 수신 서버 시작 (port 8080) — 유출 데이터를 /tmp/loot/received/에 저장
echo "[+] Starting C2 receiver on port 8080..."
mkdir -p /tmp/loot/received
python3 -c "
from http.server import HTTPServer, BaseHTTPRequestHandler
import os

class C2Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get('Content-Length', 0))
        data = self.rfile.read(length)
        fname = '/tmp/loot/received/%s' % self.path.strip('/').replace('/', '_')
        os.makedirs(os.path.dirname(fname), exist_ok=True)
        with open(fname, 'wb') as f:
            f.write(data)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'received')
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'C2 active')
    def log_message(self, format, *args):
        pass  # suppress logs
HTTPServer(('0.0.0.0', 8080), C2Handler).serve_forever()
" &
sleep 1

# 인자가 있으면 해당 명령 실행, 없으면 대기
if [ $# -gt 0 ]; then
    echo "[*] Executing: $@"
    exec "$@"
else
    echo "[*] No command specified. Waiting..."
    # 오케스트레이터가 docker exec로 명령을 보낼 수 있도록 대기
    tail -f /dev/null
fi
