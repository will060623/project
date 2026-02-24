#!/bin/bash
# ============================================================
# Docker 실행 환경 검증 스크립트
# 
# 사용법: ./test_environment.sh
#
# 검증 항목:
#   1. 이미지 빌드
#   2. 컨테이너 시작
#   3. 네트워크 격리 확인
#   4. attacker → victim 통신 확인
#   5. 외부 인터넷 차단 확인
#   6. 간단한 공격 시뮬레이션 (SSH 접속)
#   7. 정리
# ============================================================

set -e

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

PASS=0
FAIL=0

check() {
    local desc="$1"
    local cmd="$2"
    
    printf "  %-50s" "$desc"
    if eval "$cmd" > /dev/null 2>&1; then
        echo -e "${GREEN}[PASS]${NC}"
        ((PASS++)) || true
    else
        echo -e "${RED}[FAIL]${NC}"
        ((FAIL++)) || true
    fi
}

check_fail() {
    # 실패해야 통과인 테스트 (예: 외부 접속 차단 확인)
    local desc="$1"
    local cmd="$2"
    
    printf "  %-50s" "$desc"
    if eval "$cmd" > /dev/null 2>&1; then
        echo -e "${RED}[FAIL - 차단되어야 함]${NC}"
        ((FAIL++)) || true
    else
        echo -e "${GREEN}[PASS - 정상 차단됨]${NC}"
        ((PASS++)) || true
    fi
}

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "============================================"
echo "  Attack Simulator - 환경 검증"
echo "  $(date '+%Y-%m-%d %H:%M:%S')"
echo "============================================"
echo ""

# ─── Phase 1: 빌드 ───
echo -e "${YELLOW}[Phase 1] 이미지 빌드${NC}"
check "attacker 이미지 빌드" "docker-compose build attacker"
check "victim 이미지 빌드" "docker-compose build victim"
echo ""

# ─── Phase 2: 시작 ───
echo -e "${YELLOW}[Phase 2] 컨테이너 시작${NC}"
docker-compose down -v 2>/dev/null || true
check "docker-compose up" "docker-compose up -d"
sleep 3  # 서비스 시작 대기
check "attacker 컨테이너 실행 중" "docker ps | grep sim-attacker"
check "victim 컨테이너 실행 중" "docker ps | grep sim-victim"
echo ""

# ─── Phase 3: 네트워크 ───
echo -e "${YELLOW}[Phase 3] 네트워크 격리 확인${NC}"
check "attack-net 네트워크 존재" "docker network ls | grep attack"
check "attacker IP = 10.10.0.2" \
    "docker exec sim-attacker hostname -I | grep -q '10.10.0.2'"
check "victim IP = 10.10.0.3" \
    "docker exec sim-victim hostname -I | grep -q '10.10.0.3'"
echo ""

# ─── Phase 4: attacker → victim 통신 ───
echo -e "${YELLOW}[Phase 4] 내부 통신 확인${NC}"
check "attacker → victim ping" \
    "docker exec sim-attacker ping -c 2 -W 3 10.10.0.3"
check "attacker → victim SSH 포트 열림" \
    "docker exec sim-attacker bash -c 'echo | nc -w 3 10.10.0.3 22'"
check "attacker → victim HTTP 포트 열림" \
    "docker exec sim-attacker bash -c 'curl -s -o /dev/null -w %{http_code} http://10.10.0.3:80 | grep -q 200'"
echo ""

# ─── Phase 5: 외부 차단 확인 ───
echo -e "${YELLOW}[Phase 5] 외부 인터넷 차단 확인${NC}"
check_fail "attacker → 외부 인터넷 차단됨" \
    "docker exec sim-attacker ping -c 1 -W 3 8.8.8.8"
check_fail "victim → 외부 인터넷 차단됨" \
    "docker exec sim-victim ping -c 1 -W 3 8.8.8.8"
echo ""

# ─── Phase 6: 공격 시뮬레이션 ───
echo -e "${YELLOW}[Phase 6] 간단한 공격 시뮬레이션${NC}"
check "SSH 브루트포스 (약한 패스워드)" \
    "docker exec sim-attacker sshpass -p 'password123' ssh -o StrictHostKeyChecking=no victim@10.10.0.3 'whoami' | grep -q victim"
check "정보 수집 (nmap 포트 스캔)" \
    "docker exec sim-attacker nmap -sT -p 22,80 --open 10.10.0.3 | grep -q 'open'"
check "웹 서버 정보 노출 확인" \
    "docker exec sim-attacker curl -s http://10.10.0.3 | grep -q 'Apache'"
echo ""

# ─── Phase 7: 리소스 제한 확인 ───
echo -e "${YELLOW}[Phase 7] 리소스 제한 확인${NC}"
check "attacker 메모리 제한 (512M)" \
    "docker inspect sim-attacker --format='{{.HostConfig.Memory}}' | grep -q '536870912'"
check "victim 메모리 제한 (512M)" \
    "docker inspect sim-victim --format='{{.HostConfig.Memory}}' | grep -q '536870912'"
echo ""

# ─── 정리 ───
echo -e "${YELLOW}[Cleanup] 환경 정리${NC}"
check "docker-compose down" "docker-compose down -v"
echo ""

# ─── 결과 ───
echo "============================================"
echo -e "  결과: ${GREEN}PASS: $PASS${NC} / ${RED}FAIL: $FAIL${NC}"
echo "============================================"

if [ $FAIL -eq 0 ]; then
    echo -e "${GREEN}✓ 모든 테스트 통과! Docker 실행 환경 정상${NC}"
    exit 0
else
    echo -e "${RED}✗ $FAIL개 테스트 실패. 위 로그를 확인하세요.${NC}"
    exit 1
fi
