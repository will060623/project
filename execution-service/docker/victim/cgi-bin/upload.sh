#!/bin/bash
# 파일 업로드 엔드포인트 (공격 시뮬레이션 전용)
# 사용법: POST /cgi-bin/upload.sh (body가 파일 내용)
echo "Content-Type: text/plain"
echo ""

mkdir -p /tmp/uploads
cat > "/tmp/uploads/$(date +%s)"
echo "upload ok"
