# Execution Service - Docker 실행 환경

## 구조

```
docker/
├── docker-compose.yml      # 전체 환경 오케스트레이션
├── attacker/
│   ├── Dockerfile          # 공격 도구 컨테이너 (Ubuntu 기반)
│   └── entrypoint.sh       # 시작 스크립트
├── victim/
│   ├── Dockerfile          # 취약 타겟 컨테이너
│   └── entrypoint.sh       # 서비스 시작 스크립트
└── test_environment.sh     # 환경 검증 스크립트
```

## 네트워크 구조

```
┌─────────────────────────────────────────┐
│          attack-net (internal)          │
│          subnet: 10.10.0.0/24          │
│          ※ 외부 인터넷 완전 차단         │
│                                         │
│  ┌──────────────┐   ┌──────────────┐   │
│  │   attacker   │──→│    victim    │   │
│  │  10.10.0.2   │   │  10.10.0.3  │   │
│  │              │   │             │   │
│  │ • nmap       │   │ • SSH (22)  │   │
│  │ • hydra      │   │ • HTTP (80) │   │
│  │ • sqlmap     │   │ • FTP (21)  │   │
│  │ • scapy      │   │             │   │
│  └──────────────┘   └──────────────┘   │
│                                         │
│              ✕ 인터넷 ✕                  │
└─────────────────────────────────────────┘
```

## 빠른 시작

```bash
# 1. 빌드
docker-compose build

# 2. 시작
docker-compose up -d

# 3. 공격 실행 예시
docker exec sim-attacker nmap -sV 10.10.0.3
docker exec sim-attacker sshpass -p 'password123' ssh victim@10.10.0.3 whoami

# 4. 정리
docker-compose down -v
```

## 검증

```bash
chmod +x test_environment.sh
./test_environment.sh
```

## Victim 취약점 목록

| 취약점 | 상세 | 관련 TTP |
|--------|------|----------|
| 약한 SSH 패스워드 | victim:password123, root:toor | T1110 (Brute Force) |
| SSH root 로그인 허용 | PermitRootLogin yes | T1078 (Valid Accounts) |
| Apache 디렉토리 리스팅 | Options Indexes | T1083 (File Discovery) |
| 민감 파일 노출 | /home/victim/confidential/ | T1005 (Data from Local System) |
| sudo 권한 상승 | find, vim NOPASSWD | T1548 (Abuse Elevation) |
| 서버 버전 노출 | Apache 버전 헤더 | T1592 (Gather Victim Info) |

## 보안 설정

- `internal: true` — 외부 인터넷 완전 차단
- `no-new-privileges` — 권한 상승 방지 (컨테이너→호스트)
- CPU 1코어 / 메모리 512MB 제한
- 자동 재시작 비활성화 (일회성 실행)
- 로그 크기 제한 (10MB × 3)

## 주의사항

⚠️ 이 환경은 **교육/연구 목적 전용**입니다.
- 절대로 외부 네트워크에 노출하지 마세요.
- `internal: true` 설정을 제거하지 마세요.
- 실행 후 반드시 `docker-compose down -v`로 정리하세요.
