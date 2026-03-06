from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Literal

try:
    from pydantic import BaseModel, Field
except ImportError:
    BaseModel = object

    def Field(*args: Any, **kwargs: Any) -> None:  # noqa: N802
        return None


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


# ── ATT&CK 데이터 모델 (Core Service용) ──


@dataclass
class TTP:
    """MITRE ATT&CK Technique"""

    technique_id: str
    name: str
    tactics: list[str]
    platforms: list[str]
    description: str
    data_sources: list[str] | None = None
    detection: str | None = None


@dataclass
class AttackStep:
    """시나리오의 각 단계"""

    description: str
    technique: str  # "T1566.001 - Phishing: Spearphishing Attachment" 형식
    parameters: dict[str, Any] = field(default_factory=dict)
    # 하위 호환성을 위해 유지
    stage: str | None = None
    ttp_id: str | None = None


# ── Playbook 관련 모델 (Execution Service용) ──


class TestStep(BaseModel):
    """Playbook 내 개별 공격 단계."""

    technique: str = Field(
        ..., description="MITRE ATT&CK Technique ID (예: T1059.001)", max_length=20
    )
    executor: str = Field(default="bash", description="실행기 타입 (bash, python 등)")
    command: str = Field(..., description="실행할 명령어", max_length=10000)
    target: Literal["victim", "attacker"] = Field(
        default="victim", description="공격 대상 (victim, attacker)"
    )
    execution_mode: ExecutionMode | None = Field(
        default=None,
        description="실행 모드 (미지정 시 자동 선택)",
    )
    expected_output: str | None = Field(
        default=None,
        description="출력 검증 정규식 패턴 (exit 0이어도 매칭 안 되면 FAILED)",
    )


class Playbook(BaseModel):
    """공격 시나리오 Playbook."""

    scenario: str = Field(..., description="시나리오 이름", max_length=200)
    tests: list[TestStep] = Field(..., description="공격 단계 목록", min_length=1, max_length=100)
    variables: dict[str, str] = Field(
        default_factory=dict,
        description="Playbook 레벨 템플릿 변수 (기본 환경 변수를 덮어씀)",
    )


class ExecutionOptions(BaseModel):
    """실행 옵션."""

    timeout: int = Field(default=300, ge=1, le=3600, description="전체 타임아웃(초)")
    cleanup: bool = Field(default=True, description="실행 후 환경 정리 여부")


class ExecuteRequest(BaseModel):
    """POST /api/execute 요청 모델."""

    playbook: Playbook
    options: ExecutionOptions = Field(default_factory=ExecutionOptions)
    variables: dict[str, str] = Field(
        default_factory=dict,
        description="요청 레벨 템플릿 변수 (Playbook 변수보다 우선)",
    )


# ── 실행 결과 모델 ──


class StepResult(BaseModel):
    """개별 단계 실행 결과."""

    technique: str
    command: str
    execution_mode: ExecutionMode
    status: ExecutionStatus
    output: str = ""
    error: str = ""
    duration_seconds: float = 0.0


class ExecutionResult(BaseModel):
    """전체 실행 결과."""

    exec_id: str
    scenario: str
    status: ExecutionStatus
    started_at: datetime
    finished_at: datetime | None = None
    steps: list[StepResult] = Field(default_factory=list)
    total_duration_seconds: float = 0.0


# ── 레거시 호환 (Core Service 사용) ──


@dataclass
class AtomicTest:
    """개별 공격 테스트"""

    technique: str
    name: str
    executor: str
    command: str
    target: str
    execution_mode: str | None = None
    cleanup: str | None = None
    timeout: int = 60


@dataclass
class Scenario:
    """공격 시나리오"""

    scenario_name: str
    description: str
    steps: list[AttackStep]
    # 하위 호환성을 위해 유지
    name: str | None = None
    objective: str | None = None


@dataclass
class TestResult:
    """개별 테스트 결과"""

    technique: str
    status: str
    output: str = ""
    error: str | None = None
    exit_code: int | None = None
    duration_seconds: float = 0.0
    timestamp: datetime | None = None
    executor: str = "docker"
