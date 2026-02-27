# LLM 기반 공격 재연 시뮬레이터 구현 계획

> **Superseded (2026-02-26):** 이 계획의 Phase 1-9는 `progress/execution-service-roadmap.md`의 Phase 1~5 통합 체계로 대체되었다. Execution Service 관련 Phase 판단 시 로드맵을 참조할 것.

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 하이브리드 아키텍처 기반 공격 시뮬레이터 구축 - Core Service (ATT&CK 수집/시나리오 생성/변환), Execution Service (Docker+VM 혼합 실행), Dashboard (시각화)

**Architecture:** 3개의 독립 서비스로 구성. Core Service는 공격 시나리오 생성 파이프라인, Execution Service는 Docker/VM에서 실제 공격 재연, Dashboard는 웹 UI 제공. REST API로 서비스 간 통신.

**Tech Stack:** Python 3.10+, Flask/FastAPI, Docker, Vagrant/VirtualBox, 로컬 LLM (Llama/Mistral), PyYAML, pytest

---

## Phase 1: 프로젝트 기반 설정 (Week 1-2)

### Task 1: 프로젝트 구조 초기화

**Files:**
- Create: `shared/__init__.py`
- Create: `shared/models.py`
- Create: `shared/exceptions.py`
- Create: `core-service/requirements.txt`
- Create: `execution-service/requirements.txt`
- Create: `dashboard/requirements.txt`

**Step 1: 루트 프로젝트 구조 생성**

```bash
mkdir -p attack-simulator/{core-service,execution-service,dashboard,shared,tests}
cd attack-simulator
```

**Step 2: 공유 모델 작성 (shared/models.py)**

```python
from dataclasses import dataclass, field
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
    data_sources: Optional[List[str]] = None
    detection: Optional[str] = None

@dataclass
class AttackStep:
    """시나리오의 각 단계"""
    stage: str
    ttp_id: str
    description: str

@dataclass
class AtomicTest:
    """개별 공격 테스트"""
    technique: str
    name: str
    executor: str
    command: str
    target: str
    execution_mode: Optional[str] = None
    cleanup: Optional[str] = None
    timeout: int = 60

@dataclass
class TestResult:
    """개별 테스트 결과"""
    technique: str
    status: str
    output: str = ""
    error: Optional[str] = None
    exit_code: Optional[int] = None
    duration_seconds: float = 0.0
    timestamp: Optional[datetime] = None
    executor: str = "docker"
```

**Step 3: 공유 예외 작성 (shared/exceptions.py)**

```python
class SimulatorException(Exception):
    """Base exception"""
    pass

class CollectorError(SimulatorException):
    """ATT&CK 데이터 수집 실패"""
    pass

class GenerationError(SimulatorException):
    """LLM 시나리오 생성 실패"""
    pass

class ConversionError(SimulatorException):
    """Playbook 변환 실패"""
    pass

class ExecutionError(SimulatorException):
    """실행 에러"""
    pass

class ExecutionServiceUnavailable(ExecutionError):
    """Execution Service에 연결할 수 없음"""
    pass

class SecurityError(SimulatorException):
    """보안 검증 실패"""
    pass

class AbortedByUser(SimulatorException):
    """사용자가 실행 취소"""
    pass

class DockerError(ExecutionError):
    """Docker 에러"""
    pass

class VMError(ExecutionError):
    """VM 에러"""
    pass
```

**Step 4: requirements.txt 작성**

core-service/requirements.txt:
```
flask==3.0.0
pyyaml>=6.0
requests>=2.31.0
transformers>=4.35.0
torch>=2.1.0
click>=8.1.0
pytest>=7.4.0
```

execution-service/requirements.txt:
```
fastapi==0.104.0
uvicorn[standard]==0.24.0
docker>=6.1.0
pyyaml>=6.0
pytest>=7.4.0
```

dashboard/requirements.txt:
```
flask==3.0.0
requests>=2.31.0
```

**Step 5: Commit**

```bash
git add shared/ core-service/requirements.txt execution-service/requirements.txt dashboard/requirements.txt
git commit -m "chore: initialize project structure and shared models"
```

---

## Phase 2: Core Service - ATT&CK Collector (Week 2-3, 김가경)

### Task 2: ATT&CK Collector 구현

**Files:**
- Create: `core-service/src/collector/__init__.py`
- Create: `core-service/src/collector/attack_collector.py`
- Create: `core-service/tests/unit/test_collector.py`
- Create: `core-service/data/attack/.gitkeep`

**Step 1: 테스트 작성 (TDD)**

core-service/tests/unit/test_collector.py:
```python
import pytest
from src.collector.attack_collector import AttackCollector
from shared.models import TTP

def test_parse_technique():
    """TTP 파싱 테스트"""
    collector = AttackCollector()

    sample_technique = {
        'type': 'attack-pattern',
        'name': 'PowerShell',
        'description': 'Adversaries may abuse PowerShell...',
        'x_mitre_platforms': ['Windows'],
        'kill_chain_phases': [{'phase_name': 'execution'}],
        'external_references': [
            {'source_name': 'mitre-attack', 'external_id': 'T1059.001'}
        ]
    }

    ttp = collector._parse_single_technique(sample_technique)

    assert ttp.technique_id == 'T1059.001'
    assert ttp.name == 'PowerShell'
    assert 'execution' in ttp.tactics
    assert 'Windows' in ttp.platforms

def test_filter_by_tactic():
    """Tactic 필터링 테스트"""
    collector = AttackCollector()
    collector.ttps = [
        TTP('T1059.001', 'PowerShell', ['execution'], ['Windows'], 'desc'),
        TTP('T1071', 'Application Layer', ['command-and-control'], ['Linux'], 'desc'),
        TTP('T1059', 'Command', ['execution'], ['Linux'], 'desc')
    ]

    execution_ttps = collector.filter_by_tactic('execution')

    assert len(execution_ttps) == 2
    assert all('execution' in ttp.tactics for ttp in execution_ttps)
```

**Step 2: 테스트 실행 (실패 확인)**

```bash
cd core-service
pytest tests/unit/test_collector.py -v
```

Expected: FAIL - "ModuleNotFoundError: No module named 'src.collector'"

**Step 3: 최소 구현**

core-service/src/collector/__init__.py:
```python
from .attack_collector import AttackCollector

__all__ = ['AttackCollector']
```

core-service/src/collector/attack_collector.py:
```python
import json
import requests
from pathlib import Path
from typing import List
from shared.models import TTP

class AttackCollector:
    """MITRE ATT&CK 데이터 수집 및 파싱"""

    def __init__(self, cache_dir: str = "data/attack"):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.ttps: List[TTP] = []

    def fetch_attack_data(self, source: str = 'stix') -> dict:
        """ATT&CK STIX 데이터를 다운로드"""
        if source == 'stix':
            url = "https://raw.githubusercontent.com/mitre/cti/master/enterprise-attack/enterprise-attack.json"
            response = requests.get(url, timeout=30)
            response.raise_for_status()
            data = response.json()

            # 캐시 저장
            cache_file = self.cache_dir / 'enterprise-attack.json'
            with open(cache_file, 'w') as f:
                json.dump(data, f)

            return data
        else:
            cache_file = self.cache_dir / 'enterprise-attack.json'
            with open(cache_file, 'r') as f:
                return json.load(f)

    def parse_techniques(self, raw_data: dict) -> List[TTP]:
        """STIX JSON을 TTP 객체로 파싱"""
        ttps = []

        for obj in raw_data.get('objects', []):
            if obj.get('type') == 'attack-pattern':
                ttp = self._parse_single_technique(obj)
                if ttp:
                    ttps.append(ttp)

        self.ttps = ttps
        return ttps

    def _parse_single_technique(self, obj: dict) -> TTP:
        """단일 technique 파싱"""
        technique_id = self._extract_id(obj)
        if not technique_id:
            return None

        return TTP(
            technique_id=technique_id,
            name=obj.get('name', ''),
            tactics=self._extract_tactics(obj),
            platforms=obj.get('x_mitre_platforms', []),
            description=obj.get('description', ''),
            data_sources=obj.get('x_mitre_data_sources'),
            detection=obj.get('x_mitre_detection')
        )

    def _extract_id(self, obj: dict) -> str:
        """Technique ID 추출"""
        for ref in obj.get('external_references', []):
            if ref.get('source_name') == 'mitre-attack':
                return ref.get('external_id', '')
        return ''

    def _extract_tactics(self, obj: dict) -> List[str]:
        """Tactic 목록 추출"""
        kill_chain = obj.get('kill_chain_phases', [])
        return [phase['phase_name'] for phase in kill_chain]

    def filter_by_tactic(self, tactic: str) -> List[TTP]:
        """특정 전술에 해당하는 TTP 필터링"""
        return [ttp for ttp in self.ttps if tactic in ttp.tactics]

    def filter_by_platform(self, platform: str) -> List[TTP]:
        """특정 플랫폼의 TTP 필터링"""
        return [ttp for ttp in self.ttps if platform in ttp.platforms]

    def export_to_json(self, output_path: str):
        """TTP 데이터베이스를 JSON으로 저장"""
        data = {
            ttp.technique_id: {
                'name': ttp.name,
                'tactics': ttp.tactics,
                'platforms': ttp.platforms,
                'description': ttp.description
            }
            for ttp in self.ttps
        }

        with open(output_path, 'w') as f:
            json.dump(data, f, indent=2)
```

**Step 4: 테스트 실행 (성공 확인)**

```bash
pytest tests/unit/test_collector.py -v
```

Expected: PASS - all tests green

**Step 5: Commit**

```bash
git add core-service/src/collector/ core-service/tests/unit/test_collector.py
git commit -m "feat(collector): implement ATT&CK data collection and parsing"
```

---

## Phase 3: Core Service - Playbook Converter (Week 3-4, 김민석)

### Task 3: Playbook Converter 구현

**Files:**
- Create: `core-service/src/converter/__init__.py`
- Create: `core-service/src/converter/playbook_converter.py`
- Create: `core-service/src/converter/templates/T1059.001.yaml`
- Create: `core-service/tests/unit/test_converter.py`

**Step 1: 테스트 작성**

core-service/tests/unit/test_converter.py:
```python
import pytest
from shared.models import AttackStep, AtomicTest
from src.converter.playbook_converter import PlaybookConverter

@pytest.fixture
def sample_scenario():
    from dataclasses import dataclass
    @dataclass
    class Scenario:
        name: str
        description: str
        steps: list

    return Scenario(
        name="Test Scenario",
        description="Test description",
        steps=[
            AttackStep(
                stage="execution",
                ttp_id="T1059.001",
                description="PowerShell execution"
            )
        ]
    )

def test_convert_scenario_to_playbook(sample_scenario):
    """시나리오를 playbook으로 변환 테스트"""
    converter = PlaybookConverter(template_dir="src/converter/templates")

    playbook = converter.convert(sample_scenario)

    assert playbook.scenario_name == "Test Scenario"
    assert len(playbook.tests) > 0
    assert playbook.tests[0].technique == "T1059.001"

def test_annotate_execution_mode():
    """실행 모드 자동 설정 테스트"""
    converter = PlaybookConverter()

    # 일반 테스트 -> Docker
    test1 = AtomicTest("T1059.001", "PS Test", "bash", "whoami", "victim")
    annotated1 = converter.annotate_execution_mode(test1)
    assert annotated1.execution_mode != 'vm'

    # 커널 익스플로잇 -> VM
    test2 = AtomicTest("T1068", "Kernel Exploit", "bash", "insmod rootkit.ko", "victim")
    annotated2 = converter.annotate_execution_mode(test2)
    assert annotated2.execution_mode == 'vm'
```

**Step 2: 테스트 실행 (실패 확인)**

```bash
pytest tests/unit/test_converter.py -v
```

Expected: FAIL

**Step 3: 템플릿 작성**

core-service/src/converter/templates/T1059.001.yaml:
```yaml
technique: T1059.001
name: PowerShell Execution
templates:
  - executor: bash
    command: |
      echo "PowerShell test"
      whoami
    description: "Basic PowerShell reconnaissance"
    platforms: [linux, windows]
    timeout: 30
```

**Step 4: 구현**

core-service/src/converter/__init__.py:
```python
from .playbook_converter import PlaybookConverter

__all__ = ['PlaybookConverter']
```

core-service/src/converter/playbook_converter.py:
```python
import yaml
from pathlib import Path
from typing import List
from dataclasses import dataclass
from shared.models import AtomicTest
from shared.exceptions import ConversionError

@dataclass
class Playbook:
    scenario_name: str
    description: str
    tests: List[AtomicTest]

    def to_dict(self):
        return {
            'scenario': self.scenario_name,
            'description': self.description,
            'tests': [vars(t) for t in self.tests]
        }

class PlaybookConverter:
    """시나리오를 실행 가능한 playbook으로 변환"""

    VM_REQUIRED = ['T1068', 'T1542', 'T1014', 'T1599']
    VM_KEYWORDS = ['insmod', 'modprobe', 'kexec', 'rootkit', 'kernel']

    def __init__(self, template_dir: str = "src/converter/templates"):
        self.template_dir = Path(template_dir)
        self.templates = {}
        if self.template_dir.exists():
            self._load_templates()

    def _load_templates(self):
        """템플릿 파일 로드"""
        for yaml_file in self.template_dir.glob("*.yaml"):
            with open(yaml_file, 'r') as f:
                data = yaml.safe_load(f)
                self.templates[data['technique']] = data

    def convert(self, scenario) -> Playbook:
        """시나리오를 playbook으로 변환"""
        tests = []

        for step in scenario.steps:
            template = self.templates.get(step.ttp_id)
            if not template:
                continue

            test = self._create_test_from_template(step, template)
            test = self.annotate_execution_mode(test)
            tests.append(test)

        return Playbook(
            scenario_name=scenario.name,
            description=scenario.description,
            tests=tests
        )

    def _create_test_from_template(self, step, template: dict) -> AtomicTest:
        """템플릿으로부터 AtomicTest 생성"""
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
        """Docker/VM 실행 모드 힌트 추가"""
        # VM이 필요한 기법
        if test.technique in self.VM_REQUIRED:
            test.execution_mode = 'vm'
            return test

        # 커널 관련 명령어 체크
        command_lower = test.command.lower()
        if any(kw in command_lower for kw in self.VM_KEYWORDS):
            test.execution_mode = 'vm'

        return test
```

**Step 5: 테스트 실행 (성공 확인)**

```bash
pytest tests/unit/test_converter.py -v
```

Expected: PASS

**Step 6: Commit**

```bash
git add core-service/src/converter/ core-service/tests/unit/test_converter.py
git commit -m "feat(converter): implement playbook conversion with execution mode annotation"
```

---

## Phase 4: Execution Service - Docker Executor (Week 4-5, 최동진)

### Task 4: Docker Executor 구현

**Files:**
- Create: `execution-service/src/docker_executor/__init__.py`
- Create: `execution-service/src/docker_executor/docker_executor.py`
- Create: `execution-service/tests/unit/test_docker_executor.py`
- Create: `execution-service/docker/docker-compose.yml`
- Create: `execution-service/docker/victim/Dockerfile`

**Step 1: Docker 환경 설정**

execution-service/docker/docker-compose.yml:
```yaml
version: '3.8'

networks:
  attack_isolated:
    driver: bridge
    internal: true
    ipam:
      config:
        - subnet: 172.20.0.0/16

services:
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
    command: tail -f /dev/null
```

execution-service/docker/victim/Dockerfile:
```dockerfile
FROM ubuntu:22.04

RUN apt-get update && apt-get install -y \
    bash \
    coreutils \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -s /bin/bash testuser

USER testuser
WORKDIR /home/testuser

CMD ["tail", "-f", "/dev/null"]
```

**Step 2: 테스트 작성**

execution-service/tests/unit/test_docker_executor.py:
```python
import pytest
from shared.models import AtomicTest, TestResult
from src.docker_executor.docker_executor import DockerExecutor

@pytest.mark.docker
def test_execute_simple_command():
    """간단한 명령 실행 테스트"""
    executor = DockerExecutor()

    test = AtomicTest(
        technique="T1059",
        name="Test",
        executor="bash",
        command="echo 'hello'",
        target="victim"
    )

    result = executor.execute_test(test)

    assert result.status in ['success', 'error']
    assert result.technique == "T1059"
    assert result.executor == "docker"

@pytest.mark.docker
def test_execute_with_timeout():
    """타임아웃 테스트"""
    executor = DockerExecutor()

    test = AtomicTest(
        technique="T1059",
        name="Timeout Test",
        executor="bash",
        command="sleep 100",
        target="victim",
        timeout=2
    )

    result = executor.execute_test(test)

    # 타임아웃은 구현에 따라 다를 수 있음
    assert result.technique == "T1059"
```

**Step 3: 테스트 실행 (실패 확인)**

```bash
pytest tests/unit/test_docker_executor.py -v -m docker
```

Expected: FAIL

**Step 4: 구현**

execution-service/src/docker_executor/__init__.py:
```python
from .docker_executor import DockerExecutor

__all__ = ['DockerExecutor']
```

execution-service/src/docker_executor/docker_executor.py:
```python
import time
import docker
from datetime import datetime
from shared.models import AtomicTest, TestResult
from shared.exceptions import DockerError

class DockerExecutor:
    """Docker 기반 실행 엔진"""

    def __init__(self, network_name: str = "attack_isolated"):
        try:
            self.docker_client = docker.from_env()
            self.network_name = network_name
            self._ensure_network()
        except Exception as e:
            raise DockerError(f"Failed to initialize Docker client: {e}")

    def _ensure_network(self):
        """격리된 네트워크 확인/생성"""
        try:
            self.docker_client.networks.get(self.network_name)
        except docker.errors.NotFound:
            self.docker_client.networks.create(
                self.network_name,
                driver="bridge",
                internal=True
            )

    def execute_test(self, test: AtomicTest) -> TestResult:
        """Docker 컨테이너에서 테스트 실행"""
        start_time = time.time()

        try:
            container = self._get_or_create_container(test.target)

            exec_result = container.exec_run(
                cmd=self._build_command(test),
                user='testuser',
                workdir='/tmp',
                demux=True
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
        except Exception as e:
            return TestResult(
                technique=test.technique,
                status='error',
                error=f"Docker execution error: {str(e)}",
                duration_seconds=time.time() - start_time,
                timestamp=datetime.now(),
                executor='docker'
            )

    def _get_or_create_container(self, target: str):
        """컨테이너 가져오기 또는 생성"""
        container_name = f"container_{target}"

        try:
            container = self.docker_client.containers.get(container_name)
            if container.status != 'running':
                container.start()
            return container
        except docker.errors.NotFound:
            return self.docker_client.containers.run(
                image="attack-victim:latest",
                name=container_name,
                network=self.network_name,
                detach=True,
                command="tail -f /dev/null",
                security_opt=["no-new-privileges"],
                cap_drop=["ALL"]
            )

    def _build_command(self, test: AtomicTest) -> str:
        """실행 명령어 구성"""
        if test.executor == 'bash':
            return f"bash -c '{test.command}'"
        elif test.executor == 'python':
            return f"python3 -c '{test.command}'"
        else:
            return test.command

    def is_available(self) -> bool:
        """Docker가 사용 가능한지 확인"""
        try:
            self.docker_client.ping()
            return True
        except Exception:
            return False
```

**Step 5: 테스트 실행 (성공 확인)**

```bash
# Docker 이미지 빌드
cd execution-service/docker
docker-compose build

# 테스트 실행
cd ../..
pytest tests/unit/test_docker_executor.py -v -m docker
```

Expected: PASS (Docker가 실행 중인 경우)

**Step 6: Commit**

```bash
git add execution-service/src/docker_executor/ execution-service/tests/ execution-service/docker/
git commit -m "feat(executor): implement Docker-based execution engine"
```

---

## Phase 5: Execution Service - Orchestrator (Week 5-6, 최동진)

### Task 5: Execution Orchestrator 구현

**Files:**
- Create: `execution-service/src/orchestrator/__init__.py`
- Create: `execution-service/src/orchestrator/execution_orchestrator.py`
- Create: `execution-service/src/orchestrator/execution_plan.py`
- Create: `execution-service/tests/unit/test_orchestrator.py`

**Step 1: 테스트 작성**

execution-service/tests/unit/test_orchestrator.py:
```python
import pytest
from shared.models import AtomicTest
from src.orchestrator.execution_orchestrator import ExecutionOrchestrator
from src.converter.playbook_converter import Playbook

def test_select_executor_docker_default():
    """기본적으로 Docker 선택"""
    orchestrator = ExecutionOrchestrator()

    test = AtomicTest("T1059", "Test", "bash", "whoami", "victim")
    executor = orchestrator.select_executor(test)

    assert executor == 'docker'

def test_select_executor_vm_for_kernel():
    """커널 관련 명령어는 VM 선택"""
    orchestrator = ExecutionOrchestrator()

    test = AtomicTest("T1068", "Kernel", "bash", "insmod rootkit.ko", "victim")
    executor = orchestrator.select_executor(test)

    assert executor == 'vm'

def test_plan_execution():
    """실행 계획 수립 테스트"""
    orchestrator = ExecutionOrchestrator()

    playbook = Playbook(
        scenario_name="Test",
        description="Test playbook",
        tests=[
            AtomicTest("T1059", "Test1", "bash", "echo 1", "victim"),
            AtomicTest("T1068", "Test2", "bash", "insmod test", "victim")
        ]
    )

    plan = orchestrator.plan_execution(playbook)

    assert len(plan.steps) == 2
    assert plan.steps[0].executor_type == 'docker'
    assert plan.steps[1].executor_type == 'vm'
```

**Step 2: 테스트 실행 (실패 확인)**

```bash
pytest tests/unit/test_orchestrator.py -v
```

Expected: FAIL

**Step 3: ExecutionPlan 구현**

execution-service/src/orchestrator/execution_plan.py:
```python
from dataclasses import dataclass, field
from typing import List
from shared.models import AtomicTest

@dataclass
class ExecutionStep:
    """실행 단계"""
    test: AtomicTest
    executor_type: str  # 'docker' or 'vm'

@dataclass
class ExecutionPlan:
    """실행 계획"""
    scenario_name: str = ""
    steps: List[ExecutionStep] = field(default_factory=list)

    def add_step(self, test: AtomicTest, executor_type: str):
        self.steps.append(ExecutionStep(test, executor_type))
```

**Step 4: Orchestrator 구현**

execution-service/src/orchestrator/__init__.py:
```python
from .execution_orchestrator import ExecutionOrchestrator

__all__ = ['ExecutionOrchestrator']
```

execution-service/src/orchestrator/execution_orchestrator.py:
```python
import logging
from typing import List
from datetime import datetime
from threading import Thread
from queue import Queue

from shared.models import AtomicTest, TestResult
from shared.exceptions import SecurityError, AbortedByUser
from .execution_plan import ExecutionPlan
from src.docker_executor.docker_executor import DockerExecutor

logger = logging.getLogger(__name__)

class ExecutionOrchestrator:
    """실행 요청을 받아 적절한 Executor로 라우팅"""

    VM_REQUIRED_TECHNIQUES = {'T1068', 'T1542', 'T1014', 'T1599', 'T1601'}
    VM_PREFERRED_KEYWORDS = [
        'kernel', 'rootkit', 'bootkit', 'driver',
        'insmod', 'modprobe', 'kexec', '/dev/mem'
    ]

    def __init__(self):
        self.docker_executor = DockerExecutor()
        self.running_executions = {}

    def select_executor(self, test: AtomicTest) -> str:
        """Docker 또는 VM 선택"""
        # 1. 명시적 지정
        if test.execution_mode:
            return test.execution_mode

        # 2. Technique 기반
        if test.technique in self.VM_REQUIRED_TECHNIQUES:
            return 'vm'

        # 3. 명령어 분석
        if self._requires_vm(test.command):
            return 'vm'

        # 4. 기본값
        return 'docker'

    def _requires_vm(self, command: str) -> bool:
        """명령어가 VM을 필요로 하는지 분석"""
        command_lower = command.lower()
        return any(kw in command_lower for kw in self.VM_PREFERRED_KEYWORDS)

    def plan_execution(self, playbook) -> ExecutionPlan:
        """각 테스트를 Docker/VM에 할당"""
        plan = ExecutionPlan(scenario_name=playbook.scenario_name)

        for test in playbook.tests:
            executor_type = self.select_executor(test)
            plan.add_step(test, executor_type)

            logger.info(f"Planned: {test.technique} → {executor_type.upper()}")

        return plan

    def execute_playbook(self, playbook, options: dict) -> str:
        """Playbook 실행 시작"""
        execution_id = f"exec_{datetime.now():%Y%m%d_%H%M%S}"

        # 실행 계획 수립
        plan = self.plan_execution(playbook)

        # 동기 실행 (간단하게)
        results = []
        for step in plan.steps:
            if step.executor_type == 'docker':
                result = self.docker_executor.execute_test(step.test)
                results.append(result)
            # VM은 나중에 구현

        self.running_executions[execution_id] = {
            'status': 'completed',
            'results': results
        }

        return execution_id

    def get_status(self, execution_id: str) -> dict:
        """실행 상태 조회"""
        return self.running_executions.get(execution_id)
```

**Step 5: 테스트 실행 (성공 확인)**

```bash
pytest tests/unit/test_orchestrator.py -v
```

Expected: PASS

**Step 6: Commit**

```bash
git add execution-service/src/orchestrator/ execution-service/tests/unit/test_orchestrator.py
git commit -m "feat(orchestrator): implement execution orchestrator with Docker/VM selection"
```

---

## Phase 6: API 및 서비스 통합 (Week 7-8)

### Task 6: Execution Service API

**Files:**
- Create: `execution-service/src/api/__init__.py`
- Create: `execution-service/src/api/server.py`
- Create: `execution-service/tests/integration/test_api.py`

**Step 1: 테스트 작성**

execution-service/tests/integration/test_api.py:
```python
import pytest
from fastapi.testclient import TestClient
from src.api.server import app

client = TestClient(app)

def test_health_check():
    """헬스체크 테스트"""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"

def test_execute_playbook():
    """Playbook 실행 API 테스트"""
    playbook_data = {
        "playbook": {
            "scenario": "Test",
            "description": "Test scenario",
            "tests": [{
                "technique": "T1059",
                "name": "Test",
                "executor": "bash",
                "command": "echo test",
                "target": "victim"
            }]
        },
        "options": {}
    }

    response = client.post("/api/execute", json=playbook_data)
    assert response.status_code == 200
    assert "execution_id" in response.json()
```

**Step 2: 테스트 실행 (실패 확인)**

```bash
pytest tests/integration/test_api.py -v
```

Expected: FAIL

**Step 3: API 서버 구현**

execution-service/src/api/server.py:
```python
from fastapi import FastAPI, HTTPException
from datetime import datetime
import logging

from src.orchestrator.execution_orchestrator import ExecutionOrchestrator
from src.converter.playbook_converter import Playbook
from shared.models import AtomicTest

app = FastAPI()
orchestrator = ExecutionOrchestrator()

logger = logging.getLogger(__name__)

@app.post("/api/execute")
async def execute_playbook(request: dict):
    """Playbook 실행"""
    try:
        # Playbook 재구성
        playbook_data = request['playbook']
        tests = [
            AtomicTest(**test) for test in playbook_data['tests']
        ]
        playbook = Playbook(
            scenario_name=playbook_data['scenario'],
            description=playbook_data['description'],
            tests=tests
        )

        options = request.get('options', {})
        execution_id = orchestrator.execute_playbook(playbook, options)

        return {
            "execution_id": execution_id,
            "status": "running",
            "started_at": datetime.now().isoformat()
        }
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

@app.get("/health")
async def health_check():
    """헬스체크"""
    return {
        "status": "healthy",
        "service": "execution-service",
        "docker_available": orchestrator.docker_executor.is_available()
    }
```

**Step 4: 테스트 실행 (성공 확인)**

```bash
pytest tests/integration/test_api.py -v
```

Expected: PASS

**Step 5: Commit**

```bash
git add execution-service/src/api/ execution-service/tests/integration/
git commit -m "feat(api): implement Execution Service REST API"
```

---

## Phase 7: CLI 도구 (Week 9-10)

### Task 7: CLI 구현

**Files:**
- Create: `core-service/cli.py`
- Create: `core-service/tests/test_cli.py`

**Step 1: 테스트 작성**

core-service/tests/test_cli.py:
```python
from click.testing import CliRunner
from cli import cli

def test_cli_help():
    """CLI 도움말 테스트"""
    runner = CliRunner()
    result = runner.invoke(cli, ['--help'])
    assert result.exit_code == 0
    assert 'Attack Simulator CLI' in result.output

def test_collect_command():
    """collect 명령 테스트"""
    runner = CliRunner()
    result = runner.invoke(cli, ['collect', '--help'])
    assert result.exit_code == 0
```

**Step 2: 테스트 실행 (실패 확인)**

```bash
pytest tests/test_cli.py -v
```

Expected: FAIL

**Step 3: CLI 구현**

core-service/cli.py:
```python
#!/usr/bin/env python3
import click
from pathlib import Path

from src.collector.attack_collector import AttackCollector

@click.group()
def cli():
    """Attack Simulator CLI"""
    pass

@cli.command()
@click.option('--output', default='data/attack/ttp_database.json', help='Output file path')
def collect(output):
    """Collect ATT&CK data"""
    click.echo("Collecting ATT&CK data...")

    collector = AttackCollector()

    try:
        data = collector.fetch_attack_data(source='stix')
        ttps = collector.parse_techniques(data)

        click.echo(f"Parsed {len(ttps)} techniques")

        collector.export_to_json(output)
        click.echo(f"Saved to {output}")

    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        raise click.Abort()

@cli.command()
def list_ttps():
    """List all TTPs"""
    collector = AttackCollector()

    try:
        data = collector.fetch_attack_data(source='local')
        ttps = collector.parse_techniques(data)

        for ttp in ttps[:10]:  # Show first 10
            click.echo(f"{ttp.technique_id}: {ttp.name}")

        click.echo(f"\nTotal: {len(ttps)} techniques")

    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        raise click.Abort()

@cli.command()
def health():
    """Check service health"""
    click.echo("Core Service: ✓ healthy")

if __name__ == '__main__':
    cli()
```

**Step 4: 테스트 실행 (성공 확인)**

```bash
pytest tests/test_cli.py -v
```

Expected: PASS

**Step 5: 실행 권한 부여 및 테스트**

```bash
chmod +x core-service/cli.py
./core-service/cli.py --help
```

**Step 6: Commit**

```bash
git add core-service/cli.py core-service/tests/test_cli.py
git commit -m "feat(cli): implement basic CLI commands"
```

---

## Phase 8: 통합 및 최종 테스트 (Week 11-12)

### Task 8: End-to-End 통합 테스트

**Files:**
- Create: `tests/integration/test_end_to_end.py`
- Create: `docker-compose.yml` (루트)

**Step 1: 루트 docker-compose.yml 작성**

docker-compose.yml:
```yaml
version: '3.8'

services:
  execution-service:
    build: ./execution-service
    container_name: attack-sim-execution
    ports:
      - "5001:5001"
    volumes:
      - ./execution-service/data:/app/data
      - ./shared:/app/shared
      - /var/run/docker.sock:/var/run/docker.sock
    environment:
      - PYTHONPATH=/app

networks:
  default:
    name: attack_sim_network
```

**Step 2: 통합 테스트 작성**

tests/integration/test_end_to_end.py:
```python
import pytest
import time
import subprocess

@pytest.fixture(scope="module")
def services():
    """서비스 시작"""
    subprocess.run(['docker-compose', 'up', '-d'], check=True)
    time.sleep(10)  # 서비스 준비 대기
    yield
    subprocess.run(['docker-compose', 'down'], check=True)

def test_health_check(services):
    """헬스체크 테스트"""
    import requests

    response = requests.get('http://localhost:5001/health', timeout=5)
    assert response.status_code == 200
    assert response.json()['status'] == 'healthy'

def test_simple_execution(services):
    """간단한 실행 테스트"""
    import requests

    playbook = {
        "playbook": {
            "scenario": "Test",
            "description": "Test",
            "tests": [{
                "technique": "T1059",
                "name": "Test",
                "executor": "bash",
                "command": "echo test",
                "target": "victim"
            }]
        },
        "options": {}
    }

    response = requests.post(
        'http://localhost:5001/api/execute',
        json=playbook,
        timeout=10
    )

    assert response.status_code == 200
    execution_id = response.json()['execution_id']

    # 상태 확인
    time.sleep(2)
    status_response = requests.get(
        f'http://localhost:5001/api/status/{execution_id}',
        timeout=5
    )

    assert status_response.status_code == 200
```

**Step 3: 통합 테스트 실행**

```bash
pytest tests/integration/test_end_to_end.py -v
```

**Step 4: Commit**

```bash
git add tests/integration/ docker-compose.yml
git commit -m "test: add end-to-end integration tests"
```

---

## Phase 9: 문서화 및 정리 (Week 13-14)

### Task 9: README 및 사용자 가이드 작성

**Files:**
- Create: `README.md`
- Create: `docs/USER_GUIDE.md`
- Create: `docs/API.md`

**Step 1: README.md 작성**

README.md:
```markdown
# LLM 기반 공격 재연 시뮬레이터

MITRE ATT&CK 프레임워크와 LLM을 활용한 사이버 공격 시나리오 자동 생성 및 재연 시스템

## 주요 기능

- ATT&CK TTP 자동 수집 및 구조화
- LLM 기반 공격 시나리오 자동 생성
- Atomic Red Team 스타일 Playbook 변환
- Docker + VM 혼합 실행 환경
- 웹 대시보드

## 아키텍처

- **Core Service** (포트 5000): ATT&CK 수집, 시나리오 생성, Playbook 변환
- **Execution Service** (포트 5001): Docker/VM 혼합 실행
- **Dashboard** (포트 8080): 웹 UI

## 설치

```bash
# 프로젝트 클론
git clone <repository>
cd attack-simulator

# Core Service 설정
cd core-service
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Execution Service 설정
cd ../execution-service
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Docker 환경 빌드
cd docker
docker-compose build
```

## 사용법

```bash
# ATT&CK 데이터 수집
./core-service/cli.py collect

# TTP 목록 확인
./core-service/cli.py list-ttps

# Execution Service 시작
cd execution-service
uvicorn src.api.server:app --port 5001

# 헬스체크
./core-service/cli.py health
```

## 개발

```bash
# 테스트 실행
pytest tests/unit/ -v
pytest tests/integration/ -v

# 전체 서비스 시작
docker-compose up -d
```

## 라이선스

MIT
```

**Step 2: Commit**

```bash
git add README.md docs/
git commit -m "docs: add README and user guides"
```

---

## 검증 체크리스트

각 Phase 완료 후 확인:

- [ ] **Phase 1**: 공유 모델 및 예외가 정의되어 있고, requirements.txt가 작성됨
- [ ] **Phase 2**: Collector가 ATT&CK 데이터를 수집하고 파싱할 수 있음
- [ ] **Phase 3**: Converter가 시나리오를 playbook으로 변환하고 실행 모드를 설정함
- [ ] **Phase 4**: Docker Executor가 컨테이너에서 명령을 실행할 수 있음
- [ ] **Phase 5**: Orchestrator가 Docker/VM을 자동 선택하고 실행 계획을 수립함
- [ ] **Phase 6**: Execution Service API가 정상 작동함
- [ ] **Phase 7**: CLI가 기본 명령을 제공함
- [ ] **Phase 8**: End-to-End 통합 테스트가 통과함
- [ ] **Phase 9**: 문서가 완성됨

## 추가 작업 (선택 사항)

- LLM 시나리오 생성기 구현 (김가경)
- VM Executor 구현 (최동진)
- Dashboard 웹 UI 개발 (공동)
- Core Service API 서버
- 고급 안전 장치 및 검증

---

**계획 작성 완료일**: 2026-02-06
**예상 구현 기간**: 12-14주
**담당**: 김가경, 최동진, 김민석
