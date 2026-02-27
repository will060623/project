# CLAUDE.md — LLM 기반 공격 재연 시뮬레이터 (Execution Service)

## 프로젝트 개요

세종대학교 차세대 네트워크 보안 연구실(NGNS Lab) 학부연구원 프로젝트.
MITRE ATT&CK 기반 공격 시나리오를 LLM으로 자동 생성하고, Docker/VM 환경에서 재연하는 시뮬레이터.

- **프로젝트 기간**: 2026년 2월 ~ 5월 (16주)
- **참여 인원**: 김가경, 최동진, 김민석
- **현재 개발자**: 최동진 (Execution Service 담당)

## 나의 담당 영역

**Execution Service (포트 5001)** — Playbook을 받아서 Docker/VM 환경에서 공격을 자동 실행하는 서비스.

담당 모듈:
- **Orchestrator**: Docker/VM 자동 선택 및 실행 관리
- **Docker Executor**: Docker 기반 공격 실행 엔진
- **VM Executor**: Vagrant/VirtualBox 기반 VM 실행 엔진
- **Safety Guard**: 위험 명령 차단, 네트워크 격리 검증

## 전체 시스템 아키텍처

```
[MITRE ATT&CK STIX JSON]
       ↓
  Core Service (Flask, :5000) ← 김가경, 김민석 담당
  - Collector → Generator (LLM) → Converter
       ↓ Playbook YAML
       ↓ HTTP POST /api/execute
  Execution Service (FastAPI, :5001) ← 최동진 담당 ★
  - Orchestrator → Docker Executor / VM Executor
       ↓
  [실행 결과 JSON 로그]
       ↓
  Dashboard (Flask, :8080) ← 공동
```

Core Service는 아직 개발 중이므로, Mock Playbook YAML로 독립 개발한다.

## 디렉토리 구조

```
~/attack-simulator/
├── CLAUDE.md                  ← 이 파일
├── execution-service/
│   ├── docker/                ← Docker 실행 환경 (구축 완료)
│   │   ├── docker-compose.yml
│   │   ├── attacker/
│   │   │   ├── Dockerfile
│   │   │   └── entrypoint.sh
│   │   ├── victim/
│   │   │   ├── Dockerfile
│   │   │   └── entrypoint.sh
│   │   ├── test_environment.sh
│   │   └── README.md
│   ├── src/                   ← Python 소스 (TODO)
│   │   ├── orchestrator/
│   │   │   ├── __init__.py
│   │   │   ├── execution_orchestrator.py
│   │   │   ├── execution_plan.py
│   │   │   └── selector.py
│   │   ├── docker_executor/
│   │   │   ├── __init__.py
│   │   │   ├── docker_executor.py
│   │   │   └── container_manager.py
│   │   ├── vm_executor/
│   │   │   ├── __init__.py
│   │   │   ├── vm_executor.py
│   │   │   ├── vm_pool.py
│   │   │   └── vm.py
│   │   ├── api/
│   │   │   ├── __init__.py
│   │   │   └── server.py
│   │   └── common/
│   │       ├── __init__.py
│   │       ├── logging.py
│   │       ├── safety_guard.py
│   │       └── config.py
│   ├── data/
│   │   ├── playbooks/         ← Mock playbook YAML 저장
│   │   └── logs/              ← 실행 결과 로그
│   ├── tests/
│   │   ├── unit/
│   │   └── integration/
│   └── requirements.txt
└── shared/
    ├── models.py
    ├── exceptions.py
    └── utils.py
```

## 환경 정보

- **OS**: WSL2 Ubuntu 22.04 on Windows
- **Python**: 3.10+
- **Docker**: docker.io + docker-compose (WSL 네이티브)
- **Docker 데몬**: WSL에서는 `sudo service docker start`로 수동 시작 필요
- **언어**: Python (FastAPI, Docker SDK, Vagrant)

## 기술 스택 및 의존성

```
# requirements.txt에 들어갈 패키지
fastapi
uvicorn[standard]
docker               # Docker SDK for Python
python-vagrant       # Vagrant 제어
pydantic             # 데이터 모델
httpx                # 비동기 HTTP 클라이언트
pyyaml               # Playbook YAML 파싱
structlog            # 구조화 로깅
pytest               # 테스트
pytest-asyncio       # 비동기 테스트
```

## Docker 실행 환경 (구축 완료)

### 네트워크 구조
```
attack-net (internal: true — 외부 인터넷 완전 차단)
├── attacker (10.10.0.2) — nmap, hydra, sqlmap, scapy 등
└── victim   (10.10.0.3) — SSH(22), HTTP(80), FTP(21)
```

### victim 취약점 매핑
| 취약점 | 관련 ATT&CK TTP |
|--------|------------------|
| 약한 SSH 패스워드 (victim:password123) | T1110 Brute Force |
| SSH root 로그인 허용 | T1078 Valid Accounts |
| Apache 디렉토리 리스팅 | T1083 File Discovery |
| 민감 파일 노출 (/home/victim/confidential/) | T1005 Data from Local System |
| sudo 권한 상승 (find, vim NOPASSWD) | T1548 Abuse Elevation |

### 보안 설정
- `internal: true` → 외부 통신 차단 (필수, 절대 제거 금지)
- `no-new-privileges:true` → 컨테이너→호스트 권한 상승 방지
- CPU 1코어, 메모리 512MB 제한
- 일회성 실행 (restart: "no")

## Execution Service API 설계

```
POST /api/execute                   # Playbook 실행
GET  /api/status/{exec_id}          # 실행 상태 조회
DELETE /api/executions/{exec_id}    # 실행 중단

GET  /api/environments              # 사용 가능한 환경 목록
POST /api/environments/setup        # 환경 생성
DELETE /api/environments/{id}       # 환경 삭제

GET  /api/logs/{exec_id}            # 실행 로그 조회
GET  /api/logs/{exec_id}/stream     # 실시간 로그 스트리밍 (SSE)

GET  /health                        # 서비스 상태
```

### 실행 요청 JSON 예시
```json
{
  "playbook": {
    "scenario": "Ransomware Attack",
    "tests": [
      {
        "technique": "T1059.001",
        "executor": "bash",
        "command": "whoami",
        "target": "victim",
        "execution_mode": "docker"
      },
      {
        "technique": "T1068",
        "executor": "bash",
        "command": "./kernel_exploit",
        "target": "victim",
        "execution_mode": "vm"
      }
    ]
  },
  "options": {
    "timeout": 300,
    "cleanup": true
  }
}
```

## Docker vs VM 자동 선택 로직

### VM 필수 Technique
- T1068 (커널 익스플로잇)
- T1542 (Pre-OS Boot / 부트킷)
- T1014 (Rootkit)
- T1599 (Network Boundary Bridging)
- T1601 (Modify System Image / 펌웨어)

### VM 권장 키워드 (명령어에 포함 시)
`kernel`, `rootkit`, `bootkit`, `driver`, `hypervisor`, `firmware`, `bios`, `uefi`, `insmod`, `modprobe`, `kexec`

### 선택 우선순위
1. 명시적 지정 (`execution_mode` 필드) → 그대로 사용
2. Technique ID 기반 → VM 필수 목록에 있으면 VM
3. 명령어 키워드 기반 → VM 키워드 포함이면 VM
4. 기본값 → Docker (빠르고 가벼움)

## Safety Guard 규칙

### 차단 명령어 (절대 실행 금지)
```
rm -rf /
mkfs
dd if=/dev/zero of=/dev/sda
:(){ :|:& };:          # fork bomb
chmod -R 777 /
```

### VM 전용 명령어 (Docker에서 실행 시 경고)
```
insmod, modprobe, rmmod
kexec
/dev/mem, /dev/kmem
```

## 개발 Phase (통합 체계)

> 상세 로드맵: `progress/execution-service-roadmap.md`

| Phase | 내용 | Week | 상태 |
|-------|------|------|------|
| Phase 1 | 품질 마무리 + 결과 영속화 | 4 | ✅ DONE |
| Phase 2 | VM Executor (QEMU/KVM) | 5-7 | 🔧 진행 중 |
| Phase 3 | Core Service 통합 | 8-9 | 🔲 |
| Phase 4 | Dashboard | 10-12 | 🔲 |
| Phase 5 | 통합 + 데모 + 보고서 | 13-16 | 🔲 |

### ✅ Phase 1 이전 완료 (기반 구축)
1. Docker 실행 환경 (attacker/victim 컨테이너, 격리 네트워크)
2. Docker Executor — Python Docker SDK 컨테이너 제어
3. Safety Guard — 위험 명령 차단 로직
4. Orchestrator — Docker/VM 자동 선택 + 실행 흐름 관리
5. Execution Service API — FastAPI 9개 엔드포인트
6. 템플릿 변수 시스템 + 출력 검증

## 코딩 컨벤션

- Python 3.10+ (type hints 필수)
- async/await 적극 사용 (FastAPI이므로)
- docstring: Google 스타일
- 로깅: structlog 사용, JSON 형식
- 테스트: pytest, 각 모듈별 unit test 필수
- 에러 처리: shared/exceptions.py의 예외 계층 사용

## 예외 계층 (shared/exceptions.py)

```python
SimulatorException (Base)
├── ExecutionError
│   ├── ExecutionServiceUnavailable
│   ├── ExecutionServiceTimeout
│   ├── ExecutionServiceBusy
│   └── ExecutionServiceError
├── DockerError
│   ├── DockerImageNotFound
│   └── DockerNetworkError
├── VMError
│   ├── VMPoolExhausted
│   ├── VMBootTimeout
│   └── VMSnapshotError
├── SecurityError
└── AbortedByUser
```

## 주의사항

1. **보안 최우선**: 이 프로젝트는 공격 도구를 다루므로 격리가 핵심. `internal: true` 설정 절대 제거 금지.
2. **WSL 특이사항**: Docker 데몬이 자동 시작되지 않음. `sudo service docker start` 필요.
3. **Core Service 미완성**: Playbook YAML은 Mock 데이터로 대체. data/playbooks/에 샘플 저장.
4. **VM은 후순위**: Docker Executor를 먼저 완성하고 VM으로 확장.
5. **호스트 보호**: 컨테이너 리소스 제한 (CPU 1코어, 메모리 512MB) 유지.
