# ============================================================
# Attack Simulator - Attacker Container
# 경량 공격 도구 환경 (Ubuntu 기반)
# ============================================================
# Kali는 이미지가 너무 크므로 (2GB+), Ubuntu에 필요한 도구만 설치
# 실제 Kali가 필요하면 FROM kalilinux/kali-rolling 으로 교체
# ============================================================

FROM ubuntu:22.04

LABEL maintainer="NGNS Lab - Execution Service"
LABEL description="Attacker container for attack simulation"

# 비대화식 설치
ENV DEBIAN_FRONTEND=noninteractive

# 기본 공격 도구 설치
RUN apt-get update && apt-get install -y --no-install-recommends \
    # 네트워크 도구
    curl \
    wget \
    netcat-openbsd \
    nmap \
    dnsutils \
    iproute2 \
    iputils-ping \
    tcpdump \
    # 스크립팅
    python3 \
    python3-pip \
    bash \
    # 침투 도구 (경량)
    hydra \
    nikto \
    sqlmap \
    # 유틸리티
    vim-tiny \
    jq \
    openssh-client \
    sshpass \
    # 추가 도구 (playbook 실행용)
    rsync \
    net-tools \
    procps \
    zip \
    && rm -rf /var/lib/apt/lists/*

# Python 공격 라이브러리
RUN pip3 install --no-cache-dir \
    requests \
    paramiko \
    scapy \
    impacket \
    playwright

RUN python3 -m playwright install --with-deps chromium

# 작업 디렉토리
WORKDIR /attack

# 자동화 헬퍼 스크립트
COPY scripts/ /attack/scripts/
RUN chmod +x /attack/scripts/*.py

# 엔트리포인트
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]
