"""환경 기본 변수 정의 — Docker 실행 환경의 네트워크/인증 정보.

docker-compose.yml에 정의된 값을 Python dict로 관리한다.
Playbook의 {{VARIABLE_NAME}} 템플릿을 치환할 때 기본값으로 사용된다.
"""

from __future__ import annotations

# Docker 환경 기본 변수 (docker-compose.yml 기준)
DEFAULT_VARIABLES: dict[str, str] = {
    # 네트워크
    "ATTACKER_IP": "10.10.0.2",
    "VICTIM_IP": "10.10.0.3",
    "ATTACKER_HOST": "attacker",
    "VICTIM_HOST": "victim",
    "SUBNET": "10.10.0.0/24",
    "GATEWAY": "10.10.0.1",
    "INTERNAL_NET": "attack-net",

    # 서비스 포트
    "SSH_PORT": "22",
    "HTTP_PORT": "80",
    "FTP_PORT": "21",
    "ATTACKER_HTTP_PORT": "8080",

    # 인증 정보
    "VICTIM_USER": "victim",
    "VICTIM_PASSWORD": "password123",
    "ROOT_PASSWORD": "toor",

    # 경로
    "LOOT_DIR": "/tmp/loot",
}
