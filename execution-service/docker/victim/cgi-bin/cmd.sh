#!/bin/bash
# 취약 CGI 엔드포인트 — 명령 인젝션 (공격 시뮬레이션 전용)
# 사용법: /cgi-bin/cmd.sh?cmd=<명령>
echo "Content-Type: text/plain"
echo ""

# cmd= 파라미터 추출
CMD="${QUERY_STRING#cmd=}"

# URL 디코딩 (+ → space, %XX → 해당 문자)
CMD=$(printf '%b' "$(echo "$CMD" | sed 's/+/ /g;s/%\([0-9a-fA-F][0-9a-fA-F]\)/\\x\1/g')")

eval "$CMD" 2>&1 | head -100
