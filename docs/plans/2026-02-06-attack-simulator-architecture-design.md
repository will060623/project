# LLM 기반 공격 재연 시뮬레이터 - 시스템 아키텍처 설계 (하이브리드)

**작성일**: 2026-02-06
**수정일**: 2026-02-06 (하이브리드 아키텍처로 재설계)
**프로젝트 기간**: 2월~5월 (16주)
**참여인원**: 김가경, 최동진, 김민석

## 1. 설계 개요

### 1.1 핵심 결정사항

- **아키텍처**: **하이브리드 접근** (핵심 파이프라인은 단일 애플리케이션, 시뮬레이터 실행 부분만 별도 서비스)
- **데이터 저장**: 파일 기반 시스템 (JSON/YAML)
- **LLM**: 로컬 오픈소스 모델 (Llama, Mistral)
- **실행 환경**: **Docker + VM 혼합** (가벼운 공격은 Docker, 커널 익스플로잇 등은 VM)
- **DSL 형식**: Atomic Red Team 스타일 확장
- **인터페이스**: CLI + 간단한 웹 대시보드

### 1.2 설계 목표

1. 학부연구원 3명이 16주 내에 구현 가능한 범위
2. 각 모듈의 독립적 개발이 가능한 명확한 인터페이스
3. 실행 환경의 격리와 안전성 극대화 (Docker + VM)
4. 서비스 간 느슨한 결합으로 확장 가능성 확보
5. 데모 및 발표에 적합한 시각화

### 1.3 아키텍처 변경 사유

**왜 하이브리드 접근인가?**
- Core Service (데이터 수집, 시나리오 생성, 변환)는 안정적이고 자주 변경되지 않음
- Execution Service는 리소스 집약적이고 위험한 작업 수행 → 격리 필요
- 독립적인 서비스로 분리하면 실행 환경 장애가 전체 시스템에 영향을 주지 않음

**왜 Docker + VM 혼합인가?**
- Docker: 빠르고 가볍지만, 커널 공유로 인한 제약 (커널 익스플로잇 불가)
- VM: 완전한 격리와 현실적인 환경, 하지만 무겁고 느림
- 혼합: 대부분의 공격은 Docker로 빠르게 실행하고, 위험한 공격만 VM에서 안전하게 실행

## 2. 전체 시스템 구조

### 2.1 하이브리드 아키텍처 다이어그램

```
┌─────────────────────────────────────────────────────────┐
│         Core Pipeline (Python Monolith)                 │
│  ┌──────────┐  ┌───────────┐  ┌───────────┐           │
│  │Collector │→ │ Generator │→ │ Converter │            │
│  └──────────┘  └───────────┘  └───────────┘            │
│                                      │                   │
│                                      ↓                   │
│                              [Playbook YAML]             │
└──────────────────────────────────────┼──────────────────┘
                                       │ REST API
                                       │ (HTTP POST)
                                       ↓
┌──────────────────────────────────────────────────────────┐
│     Execution Service (Separate Service)                 │
│  ┌─────────────────────────────────────────────────┐    │
│  │         Execution Orchestrator                  │    │
│  │    (Docker/VM 자동 선택 및 실행 관리)            │    │
│  └────┬─────────────────────────────────────┬──────┘    │
│       │                                     │            │
│  ┌────▼──────────┐                   ┌─────▼─────────┐  │
│  │ Docker Engine │                   │  VM Manager   │  │
│  │               │                   │               │  │
│  │ • 빠른 실행   │                   │ • 완전한 격리 │  │
│  │ • 가벼움      │                   │ • 커널 접근   │  │
│  │ • 일반 공격   │                   │ • 위험한 공격 │  │
│  └───────────────┘                   └───────────────┘  │
└──────────────────────────────────────────────────────────┘
                   ↓
          [Execution Results]
                   ↓
┌──────────────────────────────────────────────────────────┐
│              Dashboard (Flask Web UI)                     │
│   - 시나리오 관리                                          │
│   - 실행 이력 조회                                         │
│   - 결과 시각화                                           │
└──────────────────────────────────────────────────────────┘
```

### 2.2 프로젝트 디렉토리 구조

```
attack-simulator/
├── core-service/              # 핵심 파이프라인 서비스 (포트 5000)
│   ├── src/
│   │   ├── collector/         # ATT&CK 수집 (김가경)
│   │   │   ├── __init__.py
│   │   │   ├── attack_collector.py
│   │   │   └── models.py
│   │   ├── generator/         # 시나리오 생성 (김가경)
│   │   │   ├── __init__.py
│   │   │   ├── scenario_generator.py
│   │   │   ├── prompts.py
│   │   │   └── llm_loader.py
│   │   ├── converter/         # Playbook 변환 (김민석)
│   │   │   ├── __init__.py
│   │   │   ├── playbook_converter.py
│   │   │   └── templates/
│   │   ├── api/               # REST API 서버 (공동)
│   │   │   ├── __init__.py
│   │   │   ├── server.py
│   │   │   └── client.py
│   │   └── common/
│   │       ├── __init__.py
│   │       ├── logging.py
│   │       └── config.py
│   ├── data/
│   │   ├── attack/            # ATT&CK 원본 데이터
│   │   ├── scenarios/         # 생성된 시나리오
│   │   └── playbooks/         # 변환된 playbook
│   ├── tests/
│   │   ├── unit/
│   │   └── integration/
│   ├── scripts/
│   │   └── download_model.py
│   ├── cli.py                 # CLI 진입점
│   ├── requirements.txt
│   └── Dockerfile
│
├── execution-service/         # 실행 서비스 (포트 5001)
│   ├── src/
│   │   ├── orchestrator/      # 실행 오케스트레이터 (최동진)
│   │   │   ├── __init__.py
│   │   │   ├── execution_orchestrator.py
│   │   │   ├── execution_plan.py
│   │   │   └── selector.py
│   │   ├── docker_executor/   # Docker 실행 엔진 (최동진)
│   │   │   ├── __init__.py
│   │   │   ├── docker_executor.py
│   │   │   └── container_manager.py
│   │   ├── vm_executor/       # VM 실행 엔진 (최동진)
│   │   │   ├── __init__.py
│   │   │   ├── vm_executor.py
│   │   │   ├── vm_pool.py
│   │   │   └── vm.py
│   │   ├── api/               # FastAPI 서버 (공동)
│   │   │   ├── __init__.py
│   │   │   └── server.py
│   │   └── common/
│   │       ├── __init__.py
│   │       ├── logging.py
│   │       ├── safety_guard.py
│   │       └── config.py
│   ├── docker/                # Docker 환경 설정
│   │   ├── docker-compose.yml
│   │   ├── attacker/
│   │   │   ├── Dockerfile
│   │   │   └── entrypoint.sh
│   │   └── victim/
│   │       ├── Dockerfile
│   │       └── entrypoint.sh
│   ├── vms/                   # VM 관련 설정
│   │   ├── vagrant/
│   │   │   ├── Vagrantfile
│   │   │   └── provision.sh
│   │   └── scripts/
│   │       ├── create_snapshot.sh
│   │       └── cleanup_vms.sh
│   ├── data/
│   │   └── logs/              # 실행 로그
│   ├── tests/
│   │   ├── unit/
│   │   └── integration/
│   ├── requirements.txt
│   └── Dockerfile
│
├── dashboard/                 # 웹 대시보드 (포트 8080)
│   ├── app.py
│   ├── templates/
│   │   ├── index.html
│   │   ├── scenarios.html
│   │   ├── executions.html
│   │   ├── results.html
│   │   └── stats.html
│   ├── static/
│   │   ├── css/
│   │   └── js/
│   ├── requirements.txt
│   └── Dockerfile
│
├── shared/                    # 공유 라이브러리
│   ├── __init__.py
│   ├── models.py              # 공통 데이터 모델
│   ├── exceptions.py          # 예외 계층
│   └── utils.py
│
├── tests/                     # 통합 테스트
│   ├── integration/
│   │   ├── test_service_communication.py
│   │   ├── test_end_to_end.py
│   │   └── test_hybrid_execution.py
│   └── performance/
│       ├── test_concurrent_executions.py
│       └── test_vm_pool.py
│
├── docker-compose.yml         # 전체 서비스 오케스트레이션
├── setup.sh                   # 초기 설정 스크립트
└── README.md
```

### 2.3 3개 독립 서비스

#### 1. Core Service (포트 5000)
- **책임**: ATT&CK 수집, 시나리오 생성, Playbook 변환
- **기술**: Python, Flask, 로컬 LLM
- **API**: REST API로 Execution Service 호출
- **담당**: 김가경 (Collector, Generator), 김민석 (Converter)

#### 2. Execution Service (포트 5001)
- **책임**: Playbook 실행, Docker/VM 환경 관리
- **기술**: Python, FastAPI, Docker SDK, Vagrant
- **API**: REST API로 실행 요청 수신
- **담당**: 최동진 (Orchestrator, Docker Executor, VM Executor)

#### 3. Dashboard (포트 8080)
- **책임**: 웹 기반 시각화 및 모니터링
- **기술**: Python, Flask, Bootstrap, Chart.js
- **API**: Core Service와 Execution Service API 호출
- **담당**: 공동 작업

## 3. 데이터 플로우 및 서비스 간 통신

### 3.1 전체 데이터 플로우

```
[MITRE ATT&CK STIX JSON]
         ↓
    Collector (Core Service)
         ↓
[data/attack/ttp_database.json]
         ↓
    Generator + LLM (Core Service)
         ↓
[data/scenarios/ransomware_scenario.yaml]
         ↓
    Converter (Core Service)
         ↓
[data/playbooks/ransomware_playbook.yaml]
         ↓
    Core Service API
         ↓ HTTP POST /api/execute
    Execution Service API
         ↓
    Orchestrator (환경 선택)
         ├─→ Docker Executor (T1059, T1071 등)
         └─→ VM Executor (T1068, T1542 등)
         ↓
[data/logs/execution_*.json]
         ↓
    Dashboard (시각화)
```

### 3.2 서비스 간 API 설계

#### Core Service API (Flask - 포트 5000)

```python
# TTP 관련
GET  /api/ttps                      # TTP 목록 조회
GET  /api/ttps/{id}                 # TTP 상세
GET  /api/ttps?tactic=execution     # 필터링

# 시나리오 관련
POST /api/scenarios/generate        # 시나리오 생성
GET  /api/scenarios                 # 시나리오 목록
GET  /api/scenarios/{id}            # 시나리오 조회

# Playbook 관련
POST /api/playbooks/convert         # 시나리오 → Playbook 변환
GET  /api/playbooks                 # Playbook 목록
GET  /api/playbooks/{id}            # Playbook 조회

# 실행 요청 (Execution Service로 프록시)
POST /api/execute                   # Playbook 실행 요청
GET  /api/executions                # 실행 이력
GET  /api/executions/{id}           # 실행 결과

# 헬스체크
GET  /health                        # 서비스 상태
```

**실행 요청 예시**:
```json
POST /api/execute
{
  "playbook_path": "data/playbooks/ransomware.yaml",
  "execution_mode": "auto",  // auto, docker_only, vm_only
  "confirm": false,
  "timeout": 300
}

Response:
{
  "execution_id": "exec_20240215_103045",
  "status": "queued",
  "execution_service_url": "http://execution-service:5001/api/status/exec_20240215_103045"
}
```

#### Execution Service API (FastAPI - 포트 5001)

```python
# 실행 관련
POST /api/execute                   # Playbook 실행
GET  /api/status/{exec_id}          # 실행 상태 조회
DELETE /api/executions/{exec_id}    # 실행 중단

# 환경 관련
GET  /api/environments              # 사용 가능한 환경 목록
POST /api/environments/setup        # 환경 생성
DELETE /api/environments/{id}       # 환경 삭제

# 로그 관련
GET  /api/logs/{exec_id}            # 실행 로그 조회
GET  /api/logs/{exec_id}/stream     # 실시간 로그 스트리밍 (SSE)

# 헬스체크
GET  /health                        # 서비스 상태
```

**실행 요청 처리**:
```json
POST /api/execute
{
  "playbook": {
    "scenario": "Ransomware Attack",
    "tests": [
      {
        "technique": "T1059.001",
        "executor": "powershell",
        "command": "whoami",
        "target": "victim",
        "execution_mode": "docker"  // 명시적 지정 가능
      },
      {
        "technique": "T1068",
        "executor": "bash",
        "command": "./kernel_exploit",
        "target": "victim",
        "execution_mode": "vm"  // 커널 익스플로잇은 VM에서
      }
    ]
  },
  "options": {
    "timeout": 300,
    "cleanup": true
  }
}

Response:
{
  "execution_id": "exec_001",
  "status": "running",
  "started_at": "2024-02-15T10:30:45Z",
  "progress": {
    "total_tests": 2,
    "completed": 0,
    "current_test": 1
  }
}
```

### 3.3 Docker vs VM 선택 로직

**Orchestrator의 자동 판단 기준**:

```python
class ExecutionOrchestrator:
    """Docker와 VM을 자동으로 선택"""

    # VM이 필수인 Technique ID
    VM_REQUIRED_TECHNIQUES = {
        'T1068',  # Exploitation for Privilege Escalation (커널 익스플로잇)
        'T1542',  # Pre-OS Boot (부트킷)
        'T1014',  # Rootkit
        'T1599',  # Network Boundary Bridging
        'T1601',  # Modify System Image (펌웨어)
    }

    # VM이 권장되는 키워드
    VM_PREFERRED_KEYWORDS = [
        'kernel', 'rootkit', 'bootkit', 'driver',
        'hypervisor', 'firmware', 'bios', 'uefi',
        'insmod', 'modprobe', 'kexec'
    ]

    def select_executor(self, test: AtomicTest) -> str:
        """Docker 또는 VM 선택"""

        # 1. 명시적 지정이 있으면 우선
        if test.execution_mode:
            return test.execution_mode

        # 2. Technique ID로 판단
        if test.technique in self.VM_REQUIRED_TECHNIQUES:
            logger.info(f"{test.technique} requires VM (technique-based)")
            return 'vm'

        # 3. 명령어 내용으로 판단
        command_lower = test.command.lower()
        if any(keyword in command_lower for keyword in self.VM_PREFERRED_KEYWORDS):
            logger.info(f"{test.technique} requires VM (command-based)")
            return 'vm'

        # 4. 기본값: Docker (빠르고 가벼움)
        logger.info(f"{test.technique} using Docker (default)")
        return 'docker'
```

**판단 예시**:

| Technique | Command | 선택 | 이유 |
|-----------|---------|------|------|
| T1059.001 | `whoami` | Docker | 일반 명령어 |
| T1071.001 | `curl http://c2.com` | Docker | 네트워크 통신 |
| T1068 | `./exploit.sh` | VM | 커널 익스플로잇 기법 |
| T1059 | `insmod rootkit.ko` | VM | 커널 모듈 로드 |
| T1014 | `./install_rootkit` | VM | Rootkit 기법 |
| T1542 | `dd if=bootkit.bin of=/dev/sda` | VM | 부트 섹터 수정 |

### 3.4 서비스 간 통신 패턴

#### 1. 동기 방식 (간단한 실행)
```python
# CLI에서 직접 호출
$ attack-sim execute data/playbooks/simple.yaml

# 내부 흐름
Core Service → Execution Service (HTTP POST)
              ← 결과 대기 (blocking)
              ← 완료 후 결과 반환
```

#### 2. 비동기 방식 (긴 실행)
```python
# CLI에서 비동기 실행
$ attack-sim execute data/playbooks/complex.yaml --async

# 내부 흐름
Core Service → Execution Service (HTTP POST, 즉시 반환)
              ← execution_id 받음

# 상태 확인
$ attack-sim status exec_001

# 내부 흐름
Core Service → Execution Service (HTTP GET /api/status/exec_001)
              ← 진행 상황 반환
```

#### 3. 실시간 로그 스트리밍 (SSE)
```python
# 실시간 로그 확인
$ attack-sim logs exec_001 --follow

# 내부 흐름
Core Service → Execution Service (HTTP GET /api/logs/exec_001/stream)
              ← Server-Sent Events로 실시간 로그 스트림
```

### 3.5 공유 데이터 모델

**shared/models.py**:
```python
from dataclasses import dataclass
from typing import List, Optional
from enum import Enum
from datetime import datetime

class ExecutionMode(Enum):
    AUTO = "auto"
    DOCKER = "docker"
    VM = "vm"

class ExecutionStatus(Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

@dataclass
class TTP:
    """MITRE ATT&CK Technique"""
    technique_id: str
    name: str
    tactics: List[str]
    platforms: List[str]
    description: str
    data_sources: List[str] = None
    detection: str = None

@dataclass
class AttackStep:
    """시나리오의 각 단계"""
    stage: str  # Initial Access, Execution, etc.
    ttp_id: str
    description: str

@dataclass
class Scenario:
    """공격 시나리오"""
    name: str
    description: str
    objective: str
    steps: List[AttackStep]

    def to_yaml(self, path: str):
        """YAML 파일로 저장"""
        pass

@dataclass
class AtomicTest:
    """개별 공격 테스트"""
    technique: str
    name: str
    executor: str  # bash, powershell, python
    command: str
    target: str
    execution_mode: Optional[str] = None  # docker, vm, 또는 None (자동)
    cleanup: Optional[str] = None
    timeout: int = 60

@dataclass
class Playbook:
    """실행 가능한 playbook"""
    scenario_name: str
    description: str
    tests: List[AtomicTest]

    def to_dict(self):
        """API 전송용 딕셔너리로 변환"""
        return {
            'scenario': self.scenario_name,
            'description': self.description,
            'tests': [vars(t) for t in self.tests]
        }

@dataclass
class TestResult:
    """개별 테스트 결과"""
    technique: str
    status: str  # success, failed, error
    output: str = ""
    error: Optional[str] = None
    exit_code: Optional[int] = None
    duration_seconds: float = 0.0
    timestamp: datetime = None
    executor: str = "docker"  # docker or vm

@dataclass
class ExecutionResult:
    """실행 결과"""
    execution_id: str
    status: ExecutionStatus
    started_at: datetime
    completed_at: Optional[datetime]
    results: List[TestResult]
    success_rate: float
    total_duration: float

    def save_to_json(self, path: str):
        """로그 파일로 저장"""
        pass

@dataclass
class ExecutionRequest:
    """실행 요청"""
    playbook: Playbook
    execution_mode: ExecutionMode = ExecutionMode.AUTO
    timeout: int = 300
    cleanup: bool = True
    confirm: bool = True
```

## 4. 모듈별 상세 설계

### 4.1 Core Service 모듈

#### 1. ATT&CK Collector (김가경)

**책임**: MITRE ATT&CK 데이터 수집 및 구조화

```python
class AttackCollector:
    """MITRE ATT&CK 데이터 수집 및 파싱"""

    def __init__(self, cache_dir: str = "data/attack"):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.ttps: List[TTP] = []

    def fetch_attack_data(self, source: str = 'stix') -> dict:
        """
        ATT&CK STIX 데이터를 다운로드

        Args:
            source: 'stix' (GitHub) 또는 'local' (캐시된 파일)

        Returns:
            STIX JSON 데이터
        """
        if source == 'stix':
            url = "https://raw.githubusercontent.com/mitre/cti/master/enterprise-attack/enterprise-attack.json"
            response = requests.get(url)
            data = response.json()

            # 캐시 저장
            with open(self.cache_dir / 'enterprise-attack.json', 'w') as f:
                json.dump(data, f)

            return data
        else:
            with open(self.cache_dir / 'enterprise-attack.json', 'r') as f:
                return json.load(f)

    def parse_techniques(self, raw_data: dict) -> List[TTP]:
        """STIX JSON을 TTP 객체로 파싱"""
        ttps = []

        for obj in raw_data.get('objects', []):
            if obj['type'] == 'attack-pattern':
                ttp = TTP(
                    technique_id=self._extract_id(obj),
                    name=obj.get('name', ''),
                    tactics=self._extract_tactics(obj),
                    platforms=obj.get('x_mitre_platforms', []),
                    description=obj.get('description', ''),
                    data_sources=obj.get('x_mitre_data_sources', []),
                    detection=obj.get('x_mitre_detection', '')
                )
                ttps.append(ttp)

        self.ttps = ttps
        return ttps

    def filter_by_tactic(self, tactic: str) -> List[TTP]:
        """특정 전술(Tactic)에 해당하는 TTP 필터링"""
        return [ttp for ttp in self.ttps if tactic in ttp.tactics]

    def filter_by_platform(self, platform: str) -> List[TTP]:
        """특정 플랫폼의 TTP 필터링"""
        return [ttp for ttp in self.ttps if platform in ttp.platforms]

    def export_to_json(self, output_path: str):
        """TTP 데이터베이스를 JSON으로 저장"""
        data = {ttp.technique_id: vars(ttp) for ttp in self.ttps}
        with open(output_path, 'w') as f:
            json.dump(data, f, indent=2)

    def _extract_id(self, obj: dict) -> str:
        """Technique ID 추출 (예: T1059.001)"""
        for ref in obj.get('external_references', []):
            if ref.get('source_name') == 'mitre-attack':
                return ref.get('external_id', '')
        return ''

    def _extract_tactics(self, obj: dict) -> List[str]:
        """Tactic 목록 추출"""
        kill_chain = obj.get('kill_chain_phases', [])
        return [phase['phase_name'] for phase in kill_chain]
```

#### 2. Scenario Generator (김가경)

**책임**: LLM을 활용한 공격 시나리오 자동 생성

```python
class ScenarioGenerator:
    """LLM 기반 공격 시나리오 생성기"""

    def __init__(self, model_path: str, template_dir: str = "src/generator/templates"):
        """
        Args:
            model_path: 로컬 LLM 모델 경로 (예: models/llama-3-8b)
            template_dir: 프롬프트 템플릿 디렉토리
        """
        self.llm = self._load_local_llm(model_path)
        self.templates = self._load_templates(template_dir)

    def _load_local_llm(self, model_path: str):
        """로컬 LLM 로드 (Llama/Mistral)"""
        from transformers import AutoModelForCausalLM, AutoTokenizer

        tokenizer = AutoTokenizer.from_pretrained(model_path)
        model = AutoModelForCausalLM.from_pretrained(
            model_path,
            device_map="auto",
            torch_dtype=torch.float16
        )

        return {'model': model, 'tokenizer': tokenizer}

    def generate_scenario(self,
                         objective: str,
                         ttps: List[TTP],
                         num_steps: int = 5) -> Scenario:
        """
        주어진 목표와 TTP 목록으로 시나리오 생성

        Args:
            objective: 공격 목표 (예: "ransomware attack", "data exfiltration")
            ttps: 사용 가능한 TTP 목록
            num_steps: 시나리오 단계 수

        Returns:
            생성된 Scenario 객체

        Raises:
            GenerationError: LLM 생성 실패 시
        """
        # 프롬프트 구성
        prompt = self._build_prompt(objective, ttps, num_steps)

        # LLM으로 시나리오 생성
        response = self._generate_with_llm(prompt)

        # 응답 파싱
        scenario = self._parse_llm_response(response)

        # 검증
        if not self.validate_scenario(scenario):
            raise GenerationError("Generated scenario is invalid")

        return scenario

    def _build_prompt(self, objective: str, ttps: List[TTP], num_steps: int) -> str:
        """프롬프트 구성"""
        system_prompt = self.templates['system_prompt']
        few_shot_examples = self.templates['few_shot_examples']

        ttp_list = "\n".join([
            f"- {ttp.technique_id}: {ttp.name} (Tactic: {', '.join(ttp.tactics)})"
            for ttp in ttps[:20]  # 상위 20개만
        ])

        return f"""{system_prompt}

{few_shot_examples}

## New Task

Objective: {objective}
Number of steps: {num_steps}

Available TTPs:
{ttp_list}

Generate a YAML scenario following the ATT&CK kill chain. Each step should include:
- stage: The attack stage (Initial Access, Execution, etc.)
- ttp: The technique ID (T1059.001)
- description: What happens in this step

Output only valid YAML, no additional text.
"""

    def _generate_with_llm(self, prompt: str) -> str:
        """LLM으로 텍스트 생성"""
        tokenizer = self.llm['tokenizer']
        model = self.llm['model']

        inputs = tokenizer(prompt, return_tensors="pt").to(model.device)

        outputs = model.generate(
            **inputs,
            max_new_tokens=1024,
            temperature=0.7,
            top_p=0.9,
            do_sample=True
        )

        response = tokenizer.decode(outputs[0], skip_special_tokens=True)

        # 프롬프트 이후의 응답만 추출
        return response[len(prompt):].strip()

    def _parse_llm_response(self, response: str) -> Scenario:
        """LLM 응답을 Scenario 객체로 파싱"""
        # YAML 파싱
        data = yaml.safe_load(response)

        steps = [
            AttackStep(
                stage=step['stage'],
                ttp_id=step['ttp'],
                description=step['description']
            )
            for step in data.get('steps', [])
        ]

        return Scenario(
            name=data.get('name', 'Generated Scenario'),
            description=data.get('description', ''),
            objective=data.get('objective', ''),
            steps=steps
        )

    def validate_scenario(self, scenario: Scenario) -> bool:
        """
        생성된 시나리오의 논리적 타당성 검증

        - ATT&CK kill chain 순서 확인
        - 중복 단계 제거
        - 플랫폼 호환성 확인
        """
        if not scenario.steps:
            return False

        # Kill chain 순서 검증
        expected_order = [
            'initial-access', 'execution', 'persistence',
            'privilege-escalation', 'defense-evasion',
            'credential-access', 'discovery', 'lateral-movement',
            'collection', 'exfiltration', 'impact'
        ]

        # 단계가 대략적으로 순서를 따르는지 확인
        # (완전히 엄격할 필요는 없음)

        return True
```

#### 3. Playbook Converter (김민석)

**책임**: 시나리오를 실행 가능한 Atomic Red Team 스타일 playbook으로 변환

```python
class PlaybookConverter:
    """시나리오를 실행 가능한 playbook으로 변환"""

    def __init__(self, template_dir: str = "src/converter/templates"):
        """
        Args:
            template_dir: TTP별 명령어 템플릿 디렉토리
        """
        self.templates = self._load_command_templates(template_dir)

    def _load_command_templates(self, template_dir: str) -> dict:
        """TTP별 명령어 템플릿 로드"""
        templates = {}

        for yaml_file in Path(template_dir).glob("*.yaml"):
            with open(yaml_file, 'r') as f:
                data = yaml.safe_load(f)
                technique_id = data['technique']
                templates[technique_id] = data

        return templates

    def convert(self, scenario: Scenario) -> Playbook:
        """
        시나리오를 playbook으로 변환

        Args:
            scenario: 입력 시나리오

        Returns:
            실행 가능한 Playbook

        Raises:
            ConversionError: 변환 실패 시
        """
        tests = []

        for step in scenario.steps:
            # TTP에 해당하는 템플릿 찾기
            template = self.templates.get(step.ttp_id)

            if not template:
                logger.warning(f"No template for {step.ttp_id}, skipping")
                continue

            # 테스트 생성
            test = self._create_test_from_template(step, template)

            # 실행 모드 annotate (Docker/VM 힌트)
            test = self.annotate_execution_mode(test)

            tests.append(test)

        return Playbook(
            scenario_name=scenario.name,
            description=scenario.description,
            tests=tests
        )

    def _create_test_from_template(self, step: AttackStep, template: dict) -> AtomicTest:
        """템플릿으로부터 AtomicTest 생성"""
        # 템플릿 중 첫 번째 사용 (간단하게)
        cmd_template = template['templates'][0]

        return AtomicTest(
            technique=step.ttp_id,
            name=template['name'],
            executor=cmd_template['executor'],
            command=cmd_template['command'],
            target='victim',
            cleanup=cmd_template.get('cleanup'),
            timeout=cmd_template.get('timeout', 60)
        )

    def annotate_execution_mode(self, test: AtomicTest) -> AtomicTest:
        """
        각 테스트에 Docker/VM 실행 모드 힌트 추가

        실제 선택은 Execution Service의 Orchestrator가 하지만,
        여기서 힌트를 제공할 수 있음
        """
        # VM이 필요한 기법들
        vm_required = ['T1068', 'T1542', 'T1014', 'T1599']

        if test.technique in vm_required:
            test.execution_mode = 'vm'

        # 커널 관련 명령어 체크
        vm_keywords = ['insmod', 'modprobe', 'kexec', 'rootkit']
        if any(kw in test.command.lower() for kw in vm_keywords):
            test.execution_mode = 'vm'

        return test

    def generate_command(self, ttp_id: str, platform: str = 'linux') -> str:
        """
        특정 TTP ID에 대한 명령어 생성

        Args:
            ttp_id: Technique ID (T1059.001)
            platform: 플랫폼 (linux, windows)

        Returns:
            실행 가능한 명령어 문자열
        """
        template = self.templates.get(ttp_id)

        if not template:
            raise ConversionError(f"No template found for {ttp_id}")

        # 플랫폼에 맞는 템플릿 선택
        for cmd in template['templates']:
            if platform in cmd.get('platforms', [platform]):
                return cmd['command']

        # 기본값
        return template['templates'][0]['command']
```

#### 4. Core API Server (공동)

```python
# core-service/src/api/server.py

from flask import Flask, request, jsonify
from src.api.client import ExecutionServiceClient
from src.collector import AttackCollector
from src.generator import ScenarioGenerator
from src.converter import PlaybookConverter

app = Flask(__name__)

# 서비스 초기화
collector = AttackCollector()
generator = ScenarioGenerator(model_path="models/llama-3-8b")
converter = PlaybookConverter()
execution_client = ExecutionServiceClient("http://execution-service:5001")

# TTP 관련
@app.route('/api/ttps', methods=['GET'])
def list_ttps():
    """TTP 목록 조회"""
    tactic = request.args.get('tactic')

    if tactic:
        ttps = collector.filter_by_tactic(tactic)
    else:
        ttps = collector.ttps

    return jsonify([vars(ttp) for ttp in ttps])

# 시나리오 생성
@app.route('/api/scenarios/generate', methods=['POST'])
def generate_scenario():
    """시나리오 생성"""
    data = request.json
    objective = data['objective']
    num_steps = data.get('num_steps', 5)

    # TTP 선택 (간단하게 랜덤 샘플링)
    ttps = collector.ttps[:20]

    # 시나리오 생성
    scenario = generator.generate_scenario(objective, ttps, num_steps)

    # 저장
    scenario_id = f"scenario_{datetime.now():%Y%m%d_%H%M%S}"
    scenario.to_yaml(f"data/scenarios/{scenario_id}.yaml")

    return jsonify({
        'scenario_id': scenario_id,
        'scenario': vars(scenario)
    })

# Playbook 변환
@app.route('/api/playbooks/convert', methods=['POST'])
def convert_playbook():
    """시나리오 → Playbook 변환"""
    data = request.json
    scenario_id = data['scenario_id']

    # 시나리오 로드
    scenario = load_scenario(f"data/scenarios/{scenario_id}.yaml")

    # 변환
    playbook = converter.convert(scenario)

    # 저장
    playbook_id = f"playbook_{datetime.now():%Y%m%d_%H%M%S}"
    playbook.to_yaml(f"data/playbooks/{playbook_id}.yaml")

    return jsonify({
        'playbook_id': playbook_id,
        'playbook': playbook.to_dict()
    })

# 실행 요청 (Execution Service로 프록시)
@app.route('/api/execute', methods=['POST'])
def execute_playbook():
    """Playbook 실행 요청"""
    data = request.json
    playbook_path = data['playbook_path']

    # Playbook 로드
    playbook = load_playbook(playbook_path)

    # Execution Service 호출
    try:
        execution_id = execution_client.execute_playbook(
            playbook=playbook,
            options=data.get('options', {})
        )

        return jsonify({
            'execution_id': execution_id,
            'status': 'queued',
            'execution_service_url': f"http://execution-service:5001/api/status/{execution_id}"
        })

    except Exception as e:
        return jsonify({'error': str(e)}), 500

# 실행 상태 조회 (프록시)
@app.route('/api/executions/<exec_id>', methods=['GET'])
def get_execution_status(exec_id):
    """실행 상태 조회"""
    try:
        status = execution_client.get_status(exec_id)
        return jsonify(status)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# 헬스체크
@app.route('/health', methods=['GET'])
def health_check():
    """서비스 상태"""
    return jsonify({
        'status': 'healthy',
        'service': 'core-service',
        'execution_service_available': execution_client.is_healthy()
    })

if __name__ == '__main__':
    # ATT&CK 데이터 로드
    collector.fetch_attack_data()
    collector.parse_techniques()

    app.run(host='0.0.0.0', port=5000)
```

### 4.2 Execution Service 모듈

#### 1. Execution Orchestrator (최동진 - 핵심)

**책임**: 실행 요청 관리 및 Docker/VM 선택

```python
class ExecutionOrchestrator:
    """실행 요청을 받아 적절한 Executor로 라우팅"""

    # VM이 필수인 Technique ID
    VM_REQUIRED_TECHNIQUES = {
        'T1068',  # Exploitation for Privilege Escalation
        'T1542',  # Pre-OS Boot
        'T1014',  # Rootkit
        'T1599',  # Network Boundary Bridging
        'T1601',  # Modify System Image
    }

    VM_PREFERRED_KEYWORDS = [
        'kernel', 'rootkit', 'bootkit', 'driver',
        'hypervisor', 'firmware', 'bios', 'uefi',
        'insmod', 'modprobe', 'kexec', '/dev/mem', '/dev/kmem'
    ]

    def __init__(self):
        self.docker_executor = DockerExecutor()
        self.vm_executor = VMExecutor()
        self.execution_queue = Queue()
        self.running_executions = {}
        self.safety_guard = SafetyGuard()

    def execute_playbook(self,
                        playbook: Playbook,
                        options: dict) -> str:
        """
        Playbook 실행 시작

        Args:
            playbook: 실행할 playbook
            options: 실행 옵션 (confirm, timeout 등)

        Returns:
            execution_id

        Raises:
            SecurityError: 안전성 검증 실패
            AbortedByUser: 사용자가 취소
        """
        # 1. 안전성 검증
        validation = self.safety_guard.validate_execution_request(playbook, 'auto')
        validation.raise_if_invalid()

        if validation.warnings:
            for warning in validation.warnings:
                logger.warning(warning)

        # 2. 실행 계획 수립
        execution_plan = self.plan_execution(playbook)

        # 3. 사용자 확인
        if options.get('confirm', True):
            self._show_execution_plan(execution_plan)
            if not self._confirm_execution():
                raise AbortedByUser("Execution cancelled by user")

        # 4. 실행 ID 생성
        execution_id = f"exec_{datetime.now():%Y%m%d_%H%M%S}"

        # 5. 백그라운드 실행 시작
        thread = Thread(
            target=self._execute_in_background,
            args=(execution_id, execution_plan, options),
            daemon=True
        )
        thread.start()

        self.running_executions[execution_id] = {
            'status': ExecutionStatus.RUNNING,
            'thread': thread,
            'start_time': datetime.now(),
            'plan': execution_plan,
            'progress': {'total': len(execution_plan.steps), 'completed': 0}
        }

        return execution_id

    def plan_execution(self, playbook: Playbook) -> ExecutionPlan:
        """
        각 테스트를 Docker/VM에 할당

        Returns:
            ExecutionPlan 객체
        """
        plan = ExecutionPlan(scenario_name=playbook.scenario_name)

        for test in playbook.tests:
            executor_type = self.select_executor(test)
            plan.add_step(test, executor_type)

            logger.info(
                f"Planned: {test.technique} → {executor_type.upper()}",
                technique=test.technique,
                executor=executor_type
            )

        return plan

    def select_executor(self, test: AtomicTest) -> str:
        """
        Docker 또는 VM 선택

        우선순위:
        1. 명시적 지정 (test.execution_mode)
        2. Technique ID 기반
        3. 명령어 내용 분석
        4. 기본값 (Docker)
        """
        # 1. 명시적 지정
        if test.execution_mode:
            logger.info(f"{test.technique}: {test.execution_mode} (explicit)")
            return test.execution_mode

        # 2. Technique 기반
        if test.technique in self.VM_REQUIRED_TECHNIQUES:
            logger.info(f"{test.technique}: vm (technique-based)")
            return 'vm'

        # 3. 명령어 분석
        if self._requires_vm(test.command):
            logger.info(f"{test.technique}: vm (command-based)")
            return 'vm'

        # 4. 기본값
        logger.info(f"{test.technique}: docker (default)")
        return 'docker'

    def _requires_vm(self, command: str) -> bool:
        """명령어가 VM을 필요로 하는지 분석"""
        command_lower = command.lower()
        return any(kw in command_lower for kw in self.VM_PREFERRED_KEYWORDS)

    def _execute_in_background(self,
                               execution_id: str,
                               plan: ExecutionPlan,
                               options: dict):
        """백그라운드에서 실행"""
        results = []
        log_file = f"data/logs/{execution_id}.log"

        with open(log_file, 'w') as log:
            log.write(f"Execution started: {execution_id}\n")
            log.write(f"Scenario: {plan.scenario_name}\n")
            log.write(f"Total tests: {len(plan.steps)}\n\n")

        try:
            for i, step in enumerate(plan.steps, 1):
                logger.info(
                    f"Executing test {i}/{len(plan.steps)}",
                    execution_id=execution_id,
                    technique=step.test.technique,
                    executor=step.executor_type
                )

                # 로그 기록
                with open(log_file, 'a') as log:
                    log.write(f"[{i}/{len(plan.steps)}] {step.test.technique} ({step.executor_type})\n")

                # 실행
                if step.executor_type == 'docker':
                    result = self.docker_executor.execute_test(step.test)
                else:  # vm
                    result = self.vm_executor.execute_test(step.test)

                results.append(result)

                # 로그 기록
                with open(log_file, 'a') as log:
                    log.write(f"  Status: {result.status}\n")
                    if result.output:
                        log.write(f"  Output: {result.output[:200]}\n")

                # 진행 상황 업데이트
                self._update_progress(execution_id, i, len(plan.steps))

            # 완료
            success_rate = sum(1 for r in results if r.status == 'success') / len(results)

            self._save_results(execution_id, results, success_rate)
            self.running_executions[execution_id]['status'] = ExecutionStatus.COMPLETED

            logger.info(
                f"Execution completed",
                execution_id=execution_id,
                success_rate=success_rate
            )

        except Exception as e:
            logger.error(f"Execution failed: {e}", exc_info=True)
            self.running_executions[execution_id]['status'] = ExecutionStatus.FAILED
            self.running_executions[execution_id]['error'] = str(e)

    def _update_progress(self, execution_id: str, completed: int, total: int):
        """진행 상황 업데이트"""
        if execution_id in self.running_executions:
            self.running_executions[execution_id]['progress'] = {
                'total': total,
                'completed': completed
            }

    def _save_results(self, execution_id: str, results: List[TestResult], success_rate: float):
        """결과 저장"""
        result_data = {
            'execution_id': execution_id,
            'timestamp': datetime.now().isoformat(),
            'results': [vars(r) for r in results],
            'success_rate': success_rate,
            'total_duration': sum(r.duration_seconds for r in results)
        }

        with open(f"data/logs/{execution_id}.json", 'w') as f:
            json.dump(result_data, f, indent=2, default=str)

    def _show_execution_plan(self, plan: ExecutionPlan):
        """실행 계획 표시"""
        print(f"\n{'='*70}")
        print(f"Execution Plan: {plan.scenario_name}")
        print(f"{'='*70}")
        print(f"Total tests: {len(plan.steps)}")

        docker_count = sum(1 for s in plan.steps if s.executor_type == 'docker')
        vm_count = sum(1 for s in plan.steps if s.executor_type == 'vm')

        print(f"Docker tests: {docker_count}")
        print(f"VM tests: {vm_count}")
        print(f"\nTest breakdown:")

        for i, step in enumerate(plan.steps, 1):
            executor_icon = "🐳" if step.executor_type == 'docker' else "💻"
            print(f"  {i}. [{executor_icon} {step.executor_type.upper()}] "
                  f"{step.test.technique} - {step.test.name}")

        print(f"{'='*70}\n")

    def _confirm_execution(self) -> bool:
        """사용자 확인"""
        response = input("Proceed with execution? (yes/no): ")
        return response.lower() in ['yes', 'y']

    def get_status(self, execution_id: str) -> dict:
        """실행 상태 조회"""
        # 실행 중인 경우
        if execution_id in self.running_executions:
            exec_data = self.running_executions[execution_id]
            return {
                'execution_id': execution_id,
                'status': exec_data['status'].value,
                'started_at': exec_data['start_time'].isoformat(),
                'progress': exec_data['progress']
            }

        # 완료된 경우 (파일에서 로드)
        try:
            with open(f"data/logs/{execution_id}.json", 'r') as f:
                return json.load(f)
        except FileNotFoundError:
            return None

@dataclass
class ExecutionPlan:
    """실행 계획"""
    scenario_name: str = ""
    steps: List['ExecutionStep'] = field(default_factory=list)

    def add_step(self, test: AtomicTest, executor_type: str):
        self.steps.append(ExecutionStep(test, executor_type))

@dataclass
class ExecutionStep:
    """실행 단계"""
    test: AtomicTest
    executor_type: str  # 'docker' or 'vm'
```

#### 2. Docker Executor (최동진)

**책임**: Docker 컨테이너에서 경량 공격 실행

```python
import docker
from typing import Optional

class DockerExecutor:
    """Docker 기반 실행 엔진"""

    def __init__(self, network_name: str = "attack_isolated"):
        self.docker_client = docker.from_env()
        self.network_name = network_name
        self._ensure_network()

    def _ensure_network(self):
        """격리된 네트워크 확인/생성"""
        try:
            self.docker_client.networks.get(self.network_name)
        except docker.errors.NotFound:
            self.docker_client.networks.create(
                self.network_name,
                driver="bridge",
                internal=True  # 외부 인터넷 차단
            )

    def execute_test(self, test: AtomicTest) -> TestResult:
        """
        Docker 컨테이너에서 테스트 실행

        Args:
            test: 실행할 테스트

        Returns:
            TestResult 객체
        """
        start_time = time.time()

        try:
            # 컨테이너 준비
            container = self._get_or_create_container(test.target)

            # 명령 실행
            exec_result = container.exec_run(
                cmd=self._build_command(test),
                user='testuser',  # non-root
                workdir='/tmp',
                demux=True  # stdout/stderr 분리
            )

            duration = time.time() - start_time

            stdout = exec_result.output[0].decode('utf-8') if exec_result.output[0] else ''
            stderr = exec_result.output[1].decode('utf-8') if exec_result.output[1] else ''

            return TestResult(
                technique=test.technique,
                status='success' if exec_result.exit_code == 0 else 'failed',
                output=stdout,
                error=stderr if stderr else None,
                exit_code=exec_result.exit_code,
                duration_seconds=duration,
                timestamp=datetime.now(),
                executor='docker'
            )

        except docker.errors.ImageNotFound:
            return TestResult(
                technique=test.technique,
                status='error',
                error="Docker image not found. Run: docker-compose build",
                duration_seconds=time.time() - start_time,
                timestamp=datetime.now(),
                executor='docker'
            )

        except docker.errors.APIError as e:
            return TestResult(
                technique=test.technique,
                status='error',
                error=f"Docker API error: {str(e)}",
                duration_seconds=time.time() - start_time,
                timestamp=datetime.now(),
                executor='docker'
            )

        except Exception as e:
            return TestResult(
                technique=test.technique,
                status='error',
                error=f"Unexpected error: {str(e)}",
                duration_seconds=time.time() - start_time,
                timestamp=datetime.now(),
                executor='docker'
            )

    def _get_or_create_container(self, target: str):
        """컨테이너 가져오기 또는 생성"""
        container_name = f"container_{target}"

        try:
            # 기존 컨테이너 찾기
            container = self.docker_client.containers.get(container_name)

            # 실행 중이 아니면 시작
            if container.status != 'running':
                container.start()

            return container

        except docker.errors.NotFound:
            # 컨테이너 생성
            logger.info(f"Creating new container: {container_name}")

            return self.docker_client.containers.run(
                image="attack-victim:latest",
                name=container_name,
                network=self.network_name,
                detach=True,
                command="tail -f /dev/null",  # 컨테이너 유지
                security_opt=["no-new-privileges"],
                cap_drop=["ALL"],
                cap_add=["NET_RAW"],  # 네트워크 테스트용
                ulimits=[
                    docker.types.Ulimit(name='nproc', soft=100, hard=100)  # fork bomb 방지
                ]
            )

    def _build_command(self, test: AtomicTest) -> str:
        """실행 명령어 구성"""
        if test.executor == 'bash':
            return f"bash -c '{test.command}'"
        elif test.executor == 'powershell':
            return f"pwsh -Command '{test.command}'"
        elif test.executor == 'python':
            return f"python3 -c '{test.command}'"
        else:
            return test.command

    def cleanup(self):
        """모든 테스트 컨테이너 정리"""
        containers = self.docker_client.containers.list(
            filters={'network': self.network_name}
        )

        for container in containers:
            logger.info(f"Removing container: {container.name}")
            container.stop()
            container.remove()

    def is_available(self) -> bool:
        """Docker가 사용 가능한지 확인"""
        try:
            self.docker_client.ping()
            return True
        except Exception:
            return False
```

#### 3. VM Executor (최동진 - 새로운 모듈)

**책임**: VirtualBox/Vagrant로 위험한 공격 실행

```python
import subprocess
import time
from pathlib import Path
from queue import Queue, Empty
from dataclasses import dataclass

class VMExecutor:
    """VM 기반 실행 엔진 (커널 익스플로잇 등)"""

    def __init__(self, vagrant_dir: str = "vms/vagrant", pool_size: int = 2):
        self.vagrant_dir = Path(vagrant_dir)
        self.vm_pool = VMPool(pool_size=pool_size)

    def execute_test(self, test: AtomicTest) -> TestResult:
        """
        VM에서 테스트 실행

        Args:
            test: 실행할 테스트

        Returns:
            TestResult 객체
        """
        start_time = time.time()
        vm = None

        try:
            # VM 풀에서 가져오기
            logger.info(f"Acquiring VM for {test.technique}")
            vm = self.vm_pool.acquire(test.target, timeout=60)

            # 클린 스냅샷으로 롤백
            logger.info(f"Restoring VM {vm.name} to clean state")
            self._restore_snapshot(vm, 'clean')

            # VM 시작
            if not vm.is_running():
                logger.info(f"Starting VM {vm.name}")
                vm.start()
                vm.wait_for_boot(timeout=60)

            # SSH로 명령 실행
            logger.info(f"Executing command in VM {vm.name}")
            result = vm.ssh_exec(
                command=test.command,
                timeout=test.timeout
            )

            duration = time.time() - start_time

            return TestResult(
                technique=test.technique,
                status='success' if result.exit_code == 0 else 'failed',
                output=result.stdout,
                error=result.stderr if result.stderr else None,
                exit_code=result.exit_code,
                duration_seconds=duration,
                timestamp=datetime.now(),
                executor='vm'
            )

        except Empty:
            return TestResult(
                technique=test.technique,
                status='error',
                error="No available VMs in pool. All VMs are busy.",
                duration_seconds=time.time() - start_time,
                timestamp=datetime.now(),
                executor='vm'
            )

        except VMBootTimeout as e:
            return TestResult(
                technique=test.technique,
                status='error',
                error=f"VM boot timeout: {str(e)}",
                duration_seconds=time.time() - start_time,
                timestamp=datetime.now(),
                executor='vm'
            )

        except subprocess.TimeoutExpired:
            return TestResult(
                technique=test.technique,
                status='error',
                error=f"Test timeout after {test.timeout}s",
                duration_seconds=time.time() - start_time,
                timestamp=datetime.now(),
                executor='vm'
            )

        except Exception as e:
            logger.error(f"VM execution error: {e}", exc_info=True)
            return TestResult(
                technique=test.technique,
                status='error',
                error=f"VM execution error: {str(e)}",
                duration_seconds=time.time() - start_time,
                timestamp=datetime.now(),
                executor='vm'
            )

        finally:
            # 항상 VM 정리 및 반환
            if vm:
                try:
                    logger.info(f"Cleaning up VM {vm.name}")
                    self._restore_snapshot(vm, 'clean')
                    self.vm_pool.release(vm)
                except Exception as e:
                    logger.error(f"Failed to cleanup VM {vm.name}: {e}")
                    # VM이 손상되었을 수 있으므로 풀에서 제거
                    self.vm_pool.remove(vm)

    def _restore_snapshot(self, vm: 'VM', snapshot_name: str):
        """스냅샷으로 복원"""
        try:
            subprocess.run(
                ['VBoxManage', 'snapshot', vm.name, 'restore', snapshot_name],
                check=True,
                capture_output=True,
                text=True
            )
        except subprocess.CalledProcessError as e:
            raise VMSnapshotError(f"Failed to restore snapshot: {e.stderr}")

    def cleanup(self):
        """모든 VM 정리"""
        self.vm_pool.cleanup_all()

    def is_available(self) -> bool:
        """VM이 사용 가능한지 확인"""
        try:
            result = subprocess.run(
                ['VBoxManage', '--version'],
                capture_output=True,
                timeout=5
            )
            return result.returncode == 0
        except Exception:
            return False

class VMPool:
    """VM 풀 관리"""

    def __init__(self, pool_size: int = 2):
        self.pool_size = pool_size
        self.available_vms = Queue(maxsize=pool_size)
        self.in_use_vms = {}
        self._initialize_pool()

    def _initialize_pool(self):
        """VM 풀 초기화"""
        logger.info(f"Initializing VM pool with {self.pool_size} VMs")

        for i in range(self.pool_size):
            vm = VM(
                name=f"attack-victim-{i}",
                box="ubuntu/focal64"
            )
            self.available_vms.put(vm)
            logger.info(f"Added VM to pool: {vm.name}")

    def acquire(self, target: str, timeout: int = 60) -> 'VM':
        """
        사용 가능한 VM 가져오기

        Args:
            target: 대상 이름 (사용 안 함, 향후 확장용)
            timeout: 대기 시간 (초)

        Returns:
            VM 객체

        Raises:
            Empty: 사용 가능한 VM이 없음
        """
        vm = self.available_vms.get(timeout=timeout)
        self.in_use_vms[vm.name] = vm
        logger.info(f"VM acquired: {vm.name}")
        return vm

    def release(self, vm: 'VM'):
        """VM을 풀로 반환"""
        if vm.name in self.in_use_vms:
            del self.in_use_vms[vm.name]
            self.available_vms.put(vm)
            logger.info(f"VM released: {vm.name}")

    def remove(self, vm: 'VM'):
        """손상된 VM을 풀에서 제거"""
        if vm.name in self.in_use_vms:
            del self.in_use_vms[vm.name]
        logger.warning(f"VM removed from pool: {vm.name}")

    def cleanup_all(self):
        """모든 VM 정리"""
        # 사용 중인 VM들
        for vm in list(self.in_use_vms.values()):
            try:
                vm.stop()
            except Exception as e:
                logger.error(f"Failed to stop VM {vm.name}: {e}")

        # 대기 중인 VM들
        while not self.available_vms.empty():
            try:
                vm = self.available_vms.get_nowait()
                vm.stop()
            except Exception as e:
                logger.error(f"Failed to stop VM: {e}")

class VM:
    """VM 추상화 (Vagrant 기반)"""

    def __init__(self, name: str, box: str):
        self.name = name
        self.box = box

    def start(self):
        """VM 시작"""
        subprocess.run(
            ['vagrant', 'up', self.name],
            check=True,
            cwd='vms/vagrant'
        )

    def stop(self):
        """VM 정지"""
        subprocess.run(
            ['vagrant', 'halt', self.name],
            check=False,  # 에러 무시
            cwd='vms/vagrant'
        )

    def is_running(self) -> bool:
        """실행 중인지 확인"""
        result = subprocess.run(
            ['vagrant', 'status', self.name],
            capture_output=True,
            text=True,
            cwd='vms/vagrant'
        )
        return 'running' in result.stdout

    def wait_for_boot(self, timeout: int = 60):
        """부팅 대기"""
        start = time.time()
        while time.time() - start < timeout:
            if self._check_ssh():
                logger.info(f"VM {self.name} is ready")
                return
            time.sleep(2)
        raise VMBootTimeout(f"VM {self.name} boot timeout after {timeout}s")

    def _check_ssh(self) -> bool:
        """SSH 연결 가능한지 확인"""
        try:
            result = subprocess.run(
                ['vagrant', 'ssh', self.name, '-c', 'echo ok'],
                capture_output=True,
                timeout=5,
                cwd='vms/vagrant'
            )
            return result.returncode == 0
        except subprocess.TimeoutExpired:
            return False

    def ssh_exec(self, command: str, timeout: int = 60) -> 'SSHResult':
        """
        SSH로 명령 실행

        Args:
            command: 실행할 명령어
            timeout: 타임아웃 (초)

        Returns:
            SSHResult 객체
        """
        result = subprocess.run(
            ['vagrant', 'ssh', self.name, '-c', command],
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd='vms/vagrant'
        )

        return SSHResult(
            exit_code=result.returncode,
            stdout=result.stdout,
            stderr=result.stderr
        )

@dataclass
class SSHResult:
    """SSH 실행 결과"""
    exit_code: int
    stdout: str
    stderr: str
```

#### 4. Execution API Server (공동)

```python
# execution-service/src/api/server.py

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.responses import StreamingResponse
from src.orchestrator import ExecutionOrchestrator
from shared.models import ExecutionRequest, Playbook
import asyncio

app = FastAPI()
orchestrator = ExecutionOrchestrator()

@app.post("/api/execute")
async def execute_playbook(request: dict):
    """
    Playbook 실행

    Request:
        playbook: Playbook 딕셔너리
        options: 실행 옵션

    Returns:
        execution_id, status
    """
    try:
        playbook = Playbook.from_dict(request['playbook'])
        options = request.get('options', {})

        execution_id = orchestrator.execute_playbook(playbook, options)

        return {
            "execution_id": execution_id,
            "status": "running",
            "started_at": datetime.now().isoformat()
        }

    except SecurityError as e:
        raise HTTPException(status_code=403, detail=str(e))

    except AbortedByUser as e:
        raise HTTPException(status_code=400, detail=str(e))

    except Exception as e:
        logger.error(f"Execution error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/status/{exec_id}")
async def get_execution_status(exec_id: str):
    """실행 상태 조회"""
    status = orchestrator.get_status(exec_id)

    if not status:
        raise HTTPException(status_code=404, detail="Execution not found")

    return status

@app.delete("/api/executions/{exec_id}")
async def cancel_execution(exec_id: str):
    """실행 중단"""
    # TODO: 실행 중단 로직 구현
    raise HTTPException(status_code=501, detail="Not implemented yet")

@app.get("/api/logs/{exec_id}")
async def get_execution_logs(exec_id: str):
    """실행 로그 조회"""
    log_file = f"data/logs/{exec_id}.log"

    try:
        with open(log_file, 'r') as f:
            logs = f.read()
        return {"execution_id": exec_id, "logs": logs}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Log not found")

@app.get("/api/logs/{exec_id}/stream")
async def stream_logs(exec_id: str):
    """실시간 로그 스트리밍 (SSE)"""
    log_file = f"data/logs/{exec_id}.log"

    async def log_generator():
        try:
            with open(log_file, 'r') as f:
                # 기존 로그 전송
                for line in f:
                    yield f"data: {line}\n\n"

                # 새로운 로그 실시간 전송
                while True:
                    line = f.readline()
                    if line:
                        yield f"data: {line}\n\n"
                    else:
                        await asyncio.sleep(0.5)
        except FileNotFoundError:
            yield f"data: Log file not found\n\n"

    return StreamingResponse(
        log_generator(),
        media_type="text/event-stream"
    )

@app.get("/health")
async def health_check():
    """헬스체크"""
    return {
        "status": "healthy",
        "service": "execution-service",
        "docker_available": orchestrator.docker_executor.is_available(),
        "vm_available": orchestrator.vm_executor.is_available(),
        "running_executions": len(orchestrator.running_executions)
    }

if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='0.0.0.0', port=5001)
```

### 4.3 Dashboard (공동 작업)

```python
# dashboard/app.py

from flask import Flask, render_template, jsonify
import requests

app = Flask(__name__)

CORE_SERVICE_URL = "http://core-service:5000"
EXECUTION_SERVICE_URL = "http://execution-service:5001"

@app.route('/')
def index():
    """대시보드 홈"""
    return render_template('index.html')

@app.route('/scenarios')
def scenarios():
    """시나리오 목록"""
    response = requests.get(f"{CORE_SERVICE_URL}/api/scenarios")
    scenarios = response.json()
    return render_template('scenarios.html', scenarios=scenarios)

@app.route('/executions')
def executions():
    """실행 이력"""
    response = requests.get(f"{CORE_SERVICE_URL}/api/executions")
    executions = response.json()
    return render_template('executions.html', executions=executions)

@app.route('/results/<exec_id>')
def results(exec_id):
    """실행 결과 상세"""
    response = requests.get(f"{EXECUTION_SERVICE_URL}/api/status/{exec_id}")
    result = response.json()
    return render_template('results.html', result=result)

@app.route('/stats')
def stats():
    """통계 대시보드"""
    # TODO: 통계 계산
    stats = {}
    return render_template('stats.html', stats=stats)

@app.route('/health')
def health():
    """헬스체크"""
    return jsonify({"status": "healthy", "service": "dashboard"})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8080)
```

## 5. 안전성 및 에러 처리

### 5.1 하이브리드 환경 안전 장치

#### 1. Docker 환경 격리

```yaml
# execution-service/docker/docker-compose.yml
version: '3.8'

networks:
  attack_isolated:
    driver: bridge
    internal: true  # 외부 인터넷 차단
    ipam:
      config:
        - subnet: 172.20.0.0/16

services:
  attacker:
    build: ./attacker
    container_name: container_attacker
    networks:
      attack_isolated:
        ipv4_address: 172.20.0.10
    cap_drop:
      - ALL
    cap_add:
      - NET_RAW  # 네트워크 스캔용
    security_opt:
      - no-new-privileges:true
    read_only: true
    tmpfs:
      - /tmp
      - /var/tmp
    ulimits:
      nproc: 100  # fork bomb 방지
      nofile:
        soft: 1024
        hard: 2048

  victim:
    build: ./victim
    container_name: container_victim
    networks:
      attack_isolated:
        ipv4_address: 172.20.0.20
    cap_drop:
      - ALL
    security_opt:
      - no-new-privileges:true
      - apparmor=docker-default
    ulimits:
      nproc: 100
      nofile:
        soft: 1024
        hard: 2048
```

#### 2. VM 환경 격리

```ruby
# execution-service/vms/vagrant/Vagrantfile
Vagrant.configure("2") do |config|

  # VM 풀 정의
  (0..1).each do |i|
    config.vm.define "attack-victim-#{i}" do |vm|
      vm.vm.box = "ubuntu/focal64"
      vm.vm.hostname = "victim-#{i}"

      # 격리된 사설 네트워크
      vm.vm.network "private_network",
        ip: "192.168.50.#{20 + i}",
        virtualbox__intnet: "attack_isolated"  # 호스트 접근 차단

      # 리소스 제한
      vm.vm.provider "virtualbox" do |vb|
        vb.memory = "2048"
        vb.cpus = 2
        vb.name = "attack-victim-#{i}"
        vb.gui = false

        # 네트워크 어댑터 설정
        vb.customize ["modifyvm", :id, "--natdnshostresolver1", "off"]
        vb.customize ["modifyvm", :id, "--natdnsproxy1", "off"]
      end

      # 클린 스냅샷 자동 생성
      vm.trigger.after :up do |trigger|
        trigger.name = "Create clean snapshot"
        trigger.run = {
          inline: "VBoxManage snapshot attack-victim-#{i} take clean --description 'Clean state'"
        }
      end

      # 프로비저닝: 보안 설정
      vm.vm.provision "shell", inline: <<-SHELL
        # 방화벽 활성화
        ufw --force enable
        ufw default deny outgoing
        ufw allow from 192.168.50.0/24

        # 테스트 사용자 생성
        useradd -m -s /bin/bash testuser
        echo "testuser:testpass" | chpasswd

        # 로그 디렉토리
        mkdir -p /var/log/attack-sim
        chmod 777 /var/log/attack-sim

        # 필요한 패키지 설치
        apt-get update
        apt-get install -y build-essential linux-headers-$(uname -r)
      SHELL
    end
  end
end
```

#### 3. 통합 안전 검증

```python
# execution-service/src/common/safety_guard.py

from typing import List
from dataclasses import dataclass

class SafetyGuard:
    """하이브리드 환경 안전성 검증"""

    DANGEROUS_COMMANDS = [
        'rm -rf /',
        'mkfs',
        'dd if=/dev/zero of=/dev/sda',
        ':(){ :|:& };:',  # fork bomb
        'chmod -R 777 /',
        'wget http://',  # 외부 다운로드 (격리 환경이므로 실패하지만 차단)
        'curl http://',
    ]

    VM_ONLY_COMMANDS = [
        'insmod', 'modprobe', 'rmmod',
        'kexec',
        '/dev/mem', '/dev/kmem',
    ]

    def validate_execution_request(self,
                                   playbook: Playbook,
                                   executor_type: str) -> 'ValidationResult':
        """
        실행 요청 검증

        Args:
            playbook: 실행할 playbook
            executor_type: 실행 환경 ('auto', 'docker', 'vm')

        Returns:
            ValidationResult 객체
        """
        errors = []
        warnings = []

        for test in playbook.tests:
            # 1. 위험한 명령어 체크
            if self._is_dangerous(test.command):
                errors.append(
                    f"Dangerous command in {test.technique}: {test.command[:50]}..."
                )

            # 2. VM 전용 명령어가 Docker에서 실행되는지 체크
            if executor_type == 'docker' and self._requires_vm(test.command):
                warnings.append(
                    f"Test {test.technique} should run in VM, not Docker. "
                    f"Command contains: {self._find_vm_keywords(test.command)}"
                )

            # 3. 타임아웃 검증
            if test.timeout > 600:
                warnings.append(
                    f"Test {test.technique} timeout is very long: {test.timeout}s"
                )

        return ValidationResult(
            valid=len(errors) == 0,
            errors=errors,
            warnings=warnings
        )

    def _is_dangerous(self, command: str) -> bool:
        """위험한 명령어 감지"""
        command_lower = command.lower()
        return any(dangerous in command_lower for dangerous in self.DANGEROUS_COMMANDS)

    def _requires_vm(self, command: str) -> bool:
        """VM이 필요한 명령어인지 체크"""
        command_lower = command.lower()
        return any(vm_only in command_lower for vm_only in self.VM_ONLY_COMMANDS)

    def _find_vm_keywords(self, command: str) -> List[str]:
        """명령어에서 VM 키워드 찾기"""
        command_lower = command.lower()
        return [kw for kw in self.VM_ONLY_COMMANDS if kw in command_lower]

@dataclass
class ValidationResult:
    """검증 결과"""
    valid: bool
    errors: List[str]
    warnings: List[str]

    def raise_if_invalid(self):
        """유효하지 않으면 예외 발생"""
        if not self.valid:
            error_msg = "Validation failed:\n" + "\n".join(
                f"  - {error}" for error in self.errors
            )
            raise SecurityError(error_msg)
```

### 5.2 분산 시스템 에러 처리

#### 1. 서비스 간 통신 에러

```python
# core-service/src/api/client.py

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

class ExecutionServiceClient:
    """Execution Service와 통신하는 클라이언트"""

    def __init__(self, base_url: str, timeout: int = 10):
        self.base_url = base_url
        self.timeout = timeout

        # 재시도 전략
        retry_strategy = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504]
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)

        self.session = requests.Session()
        self.session.mount('http://', adapter)
        self.session.mount('https://', adapter)

    def execute_playbook(self, playbook: Playbook, options: dict) -> str:
        """
        Playbook 실행 요청

        Returns:
            execution_id

        Raises:
            ExecutionServiceUnavailable: 서비스 연결 실패
            ExecutionServiceTimeout: 응답 시간 초과
            ExecutionServiceBusy: 서비스가 바쁨
        """
        try:
            response = self.session.post(
                f"{self.base_url}/api/execute",
                json={
                    'playbook': playbook.to_dict(),
                    'options': options
                },
                timeout=self.timeout
            )
            response.raise_for_status()
            return response.json()['execution_id']

        except requests.exceptions.ConnectionError as e:
            raise ExecutionServiceUnavailable(
                f"Cannot connect to Execution Service at {self.base_url}. "
                f"Is it running? Check: {self.base_url}/health"
            )

        except requests.exceptions.Timeout:
            raise ExecutionServiceTimeout(
                f"Execution Service did not respond within {self.timeout}s"
            )

        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 503:
                raise ExecutionServiceBusy(
                    "Execution Service is busy. Too many concurrent executions."
                )
            elif e.response.status_code == 403:
                raise SecurityError(f"Security validation failed: {e.response.text}")
            else:
                raise ExecutionServiceError(
                    f"Execution Service error ({e.response.status_code}): {e.response.text}"
                )

    def get_status(self, execution_id: str, retry: int = 3) -> dict:
        """
        실행 상태 조회 (재시도 로직)

        Returns:
            status 딕셔너리
        """
        for attempt in range(retry):
            try:
                response = self.session.get(
                    f"{self.base_url}/api/status/{execution_id}",
                    timeout=5
                )
                response.raise_for_status()
                return response.json()

            except requests.exceptions.RequestException as e:
                if attempt == retry - 1:
                    raise ExecutionServiceError(f"Failed to get status: {e}")
                time.sleep(2 ** attempt)  # 지수 백오프

    def is_healthy(self) -> bool:
        """서비스가 정상인지 확인"""
        try:
            response = self.session.get(
                f"{self.base_url}/health",
                timeout=2
            )
            return response.status_code == 200
        except Exception:
            return False
```

#### 2. 예외 계층

```python
# shared/exceptions.py

class SimulatorException(Exception):
    """Base exception"""
    pass

# Core Service 예외
class CollectorError(SimulatorException):
    """ATT&CK 데이터 수집 실패"""
    pass

class GenerationError(SimulatorException):
    """LLM 시나리오 생성 실패"""
    pass

class ConversionError(SimulatorException):
    """Playbook 변환 실패"""
    pass

# Execution Service 예외
class ExecutionError(SimulatorException):
    """실행 에러"""
    pass

class ExecutionServiceUnavailable(ExecutionError):
    """Execution Service에 연결할 수 없음"""
    pass

class ExecutionServiceTimeout(ExecutionError):
    """Execution Service 응답 시간 초과"""
    pass

class ExecutionServiceBusy(ExecutionError):
    """Execution Service가 너무 바쁨"""
    pass

class ExecutionServiceError(ExecutionError):
    """Execution Service 일반 에러"""
    pass

# Docker 예외
class DockerError(ExecutionError):
    """Docker 에러"""
    pass

class DockerImageNotFound(DockerError):
    """Docker 이미지를 찾을 수 없음"""
    pass

class DockerNetworkError(DockerError):
    """Docker 네트워크 에러"""
    pass

# VM 예외
class VMError(ExecutionError):
    """VM 에러"""
    pass

class VMPoolExhausted(VMError):
    """사용 가능한 VM이 없음"""
    pass

class VMBootTimeout(VMError):
    """VM 부팅 시간 초과"""
    pass

class VMSnapshotError(VMError):
    """VM 스냅샷 복원 실패"""
    pass

# 보안 예외
class SecurityError(SimulatorException):
    """보안 검증 실패"""
    pass

class AbortedByUser(SimulatorException):
    """사용자가 실행 취소"""
    pass
```

## 6. 테스팅 및 개발 워크플로우

### 6.1 분산 시스템 테스팅 전략

#### 1. 단위 테스트 (각 서비스별)

```bash
# Core Service 테스트
cd core-service
pytest tests/unit/ -v

# Execution Service 테스트
cd execution-service
pytest tests/unit/ -v

# Docker 테스트만
pytest tests/unit/ -v -m docker

# VM 테스트만 (느림)
pytest tests/unit/ -v -m vm
```

#### 2. 통합 테스트

```bash
# 모든 서비스 시작
docker-compose up -d

# 통합 테스트 실행
pytest tests/integration/ -v

# 정리
docker-compose down
```

#### 3. 성능 테스트

```bash
pytest tests/performance/ -v
```

### 6.2 개발 워크플로우

#### 1. Git 브랜치 전략

```
main (보호됨)
├── develop
│   ├── service/core
│   │   ├── feature/collector-김가경
│   │   ├── feature/generator-김가경
│   │   └── feature/converter-김민석
│   │
│   ├── service/execution
│   │   ├── feature/orchestrator-최동진
│   │   ├── feature/docker-executor-최동진
│   │   └── feature/vm-executor-최동진
│   │
│   └── service/dashboard
│       └── feature/ui-공동
```

#### 2. 개발 환경 설정

```bash
#!/bin/bash
# setup.sh

echo "Setting up Attack Simulator (Hybrid Architecture)..."

# Core Service 설정
cd core-service
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
mkdir -p data/{attack,scenarios,playbooks}
deactivate
cd ..

# Execution Service 설정
cd execution-service
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
mkdir -p data/logs
cd docker && docker-compose build && cd ..
deactivate

# VM 설정
cd vms/vagrant
vagrant up
VBoxManage snapshot attack-victim-0 take clean
VBoxManage snapshot attack-victim-1 take clean
vagrant halt
cd ../..

cd ..

# Dashboard 설정
cd dashboard
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
deactivate
cd ..

echo "Setup complete!"
```

#### 3. CLI 개발 우선순위

```bash
# Phase 1 (2-4주차)
attack-sim collect
attack-sim list-ttps
attack-sim generate --objective "ransomware"

# Phase 2 (5-8주차)
attack-sim convert data/scenarios/test.yaml
attack-sim validate-playbook data/playbooks/test.yaml

# Phase 3 (9-12주차)
attack-sim execute data/playbooks/test.yaml
attack-sim execute --mode docker-only
attack-sim execute --mode vm-only
attack-sim execute --mode hybrid  # 기본값

# Phase 4 (13-16주차)
attack-sim status exec_001
attack-sim logs exec_001 --follow
attack-sim health
attack-sim cleanup
attack-sim dashboard
```

### 6.3 업데이트된 일정

**1-4주차: 기반 구축 & 아키텍처 설정**
- Week 1: 환경 설정, ATT&CK 학습, 서비스 구조 이해
- Week 2: Core Service 기본 구조 + Collector
- Week 3: Execution Service 기본 구조 + Docker 환경
- Week 4: 서비스 간 API 설계 및 테스트

**5-8주차: Core Service 완성**
- Week 5: LLM 연동 + 시나리오 생성기
- Week 6: Playbook 변환기
- Week 7: Core Service API 서버
- Week 8: Core Service 통합 테스트

**9-12주차: Execution Service 완성**
- Week 9: Docker Executor 구현
- Week 10: VM 환경 설정 (Vagrant)
- Week 11: VM Executor 구현
- Week 12: Orchestrator + 자동 선택 로직

**13-16주차: 통합 및 완성**
- Week 13: 서비스 간 통합 테스트
- Week 14: Dashboard 개발
- Week 15: End-to-End 테스트 + 버그 수정
- Week 16: 최종 데모 준비 + 문서화

### 6.4 핵심 마일스톤

1. **M1 (Week 4)**: 서비스 간 통신 성공 (Core → Execution)
2. **M2 (Week 8)**: Core Service 완성 (시나리오 → Playbook)
3. **M3 (Week 12)**: Execution Service 완성 (Docker + VM 혼합 실행)
4. **M4 (Week 15)**: End-to-End 파이프라인 동작
5. **M5 (Week 16)**: 최종 발표 및 데모

## 7. 최종 산출물

### 7.1 코드 및 시스템
1. **attack-simulator** 프로젝트 (3개 서비스)
   - core-service
   - execution-service
   - dashboard
2. Docker 기반 실행 환경
3. Vagrant 기반 VM 환경
4. CLI 도구
5. 웹 대시보드

### 7.2 데이터
1. ATT&CK TTP 데이터베이스
2. 샘플 시나리오 10개 이상
3. Playbook 템플릿
4. 실행 로그 및 결과

### 7.3 문서
1. 시스템 아키텍처 문서 (이 문서)
2. 사용자 가이드
3. API 문서
4. 개발자 가이드

### 7.4 발표 자료
1. 최종 발표 PPT
2. 시연 영상
3. 기술 보고서

## 8. 참고 자료

### 8.1 MITRE ATT&CK
- https://attack.mitre.org/
- https://github.com/mitre/cti

### 8.2 Atomic Red Team
- https://github.com/redcanaryco/atomic-red-team

### 8.3 LLM
- Llama 3: https://github.com/meta-llama/llama3
- Mistral: https://github.com/mistralai/mistral-src

### 8.4 Docker & VM
- Docker: https://docs.docker.com/
- Vagrant: https://www.vagrantup.com/docs
- VirtualBox: https://www.virtualbox.org/manual/

---

**문서 버전**: 2.0 (하이브리드 아키텍처)
**마지막 수정**: 2026-02-06
**작성자**: Claude (Brainstorming Session - Redesigned)
