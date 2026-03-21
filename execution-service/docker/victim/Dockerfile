# ============================================================
# Attack Simulator - Victim Container
# 의도적으로 취약한 타겟 환경
# ============================================================
# 실제 공격 시뮬레이션을 위해 취약한 서비스를 의도적으로 구성
# !! 절대로 외부 네트워크에 노출하지 말 것 !!
# ============================================================

FROM ubuntu:22.04

LABEL maintainer="NGNS Lab - Execution Service"
LABEL description="Victim container for attack simulation (intentionally vulnerable)"

ENV DEBIAN_FRONTEND=noninteractive

# 취약한 서비스 + 모니터링 도구 설치
RUN apt-get update && apt-get install -y --no-install-recommends \
    # 취약 서비스
    openssh-server \
    apache2 \
    vsftpd \
    # 모니터링 (공격 탐지용)
    tcpdump \
    iproute2 \
    iputils-ping \
    netcat-openbsd \
    # 시스템 도구
    python3 \
    sudo \
    cron \
    rsyslog \
    procps \
    # 추가 도구 (playbook 실행용)
    curl \
    openssl \
    zip \
    rsync \
    net-tools \
    tar \
    build-essential \
    binutils \
    && rm -rf /var/lib/apt/lists/*

# ============================================================
# 의도적 취약점 설정 (시뮬레이션 전용)
# ============================================================

# 1) SSH: 약한 패스워드 계정
RUN useradd -m -s /bin/bash victim && \
    echo "victim:password123" | chpasswd && \
    echo "root:toor" | chpasswd

# 2) SSH: 패스워드 인증 허용 (실전에선 키 인증만 써야 함)
RUN mkdir -p /run/sshd && \
    ssh-keygen -A && \
    sed -i 's/#PermitRootLogin.*/PermitRootLogin yes/' /etc/ssh/sshd_config && \
    sed -i 's/#PasswordAuthentication.*/PasswordAuthentication yes/' /etc/ssh/sshd_config

# 3) Apache: 디렉토리 리스팅 활성화
RUN sed -i 's/Options Indexes FollowSymLinks/Options Indexes FollowSymLinks/' \
    /etc/apache2/apache2.conf

# 4) 민감한 파일 배치 (데이터 유출 시뮬레이션용)
RUN mkdir -p /home/victim/confidential && \
    echo "SECRET_API_KEY=sk-fake-1234567890abcdef" > /home/victim/confidential/secrets.txt && \
    echo "DB_PASSWORD=admin123" >> /home/victim/confidential/secrets.txt && \
    echo "사내 기밀 문서입니다." > /home/victim/confidential/internal_doc.txt && \
    chown -R victim:victim /home/victim/

# 5) sudo 권한 (권한 상승 시뮬레이션)
RUN echo "victim ALL=(ALL) NOPASSWD: /usr/bin/find, /usr/bin/vim" >> /etc/sudoers

# 6) 취약한 웹페이지
RUN echo '<html><body><h1>Internal Server</h1><p>Version: Apache/2.4.41</p></body></html>' \
    > /var/www/html/index.html

# 7) 취약 CGI 엔드포인트 (공격 시뮬레이션용)
# 명령 인젝션 취약점: /cgi-bin/cmd.sh?cmd=<명령>
# 파일 업로드 엔드포인트: POST /cgi-bin/upload.sh
COPY cgi-bin/cmd.sh cgi-bin/upload.sh /usr/lib/cgi-bin/
RUN chmod +x /usr/lib/cgi-bin/cmd.sh /usr/lib/cgi-bin/upload.sh

COPY profiles/ /opt/attack-sim/profiles/
RUN chmod +x /opt/attack-sim/profiles/*.sh

COPY targets/ /opt/attack-sim/targets/
COPY scripts/ /opt/attack-sim/scripts/
RUN chmod +x /opt/attack-sim/scripts/*.sh

# 로그 디렉토리
RUN mkdir -p /var/log/attack-sim

WORKDIR /home/victim

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

# SSH(22) + HTTP(80) + FTP(21)
EXPOSE 22 80 21

ENTRYPOINT ["/entrypoint.sh"]
