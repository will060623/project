"""공격 시뮬레이터 공유 데이터 모델."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, model_validator


# ── 공통 Enum ──


class ExecutionMode(str, enum.Enum):
    """실행 환경 모드."""
    AUTO = "auto"
    DOCKER = "docker"
    VM = "vm"


class ExecutionStatus(str, enum.Enum):
    """실행 상태."""
    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    SUCCESS = "success"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"


# ── ATT&CK 데이터 모델 (Core Service용) ──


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
    description: str
    technique: str = ""  # "T1566.001 - Phishing: Spearphishing Attachment" 형식
    parameters: Dict[str, Any] = field(default_factory=dict)
    # 하위 호환성을 위해 유지
    stage: Optional[str] = None
    ttp_id: Optional[str] = None


@dataclass
class Scenario:
    """공격 시나리오"""
    scenario_name: str
    description: str
    steps: List[AttackStep]
    # 하위 호환성을 위해 유지
    name: Optional[str] = None
    objective: Optional[str] = None


# ── Playbook 관련 모델 (Execution Service용) ──


class TestStep(BaseModel):
    """Playbook 내 개별 공격 단계."""
    technique: str = Field(..., description="MITRE ATT&CK Technique ID (예: T1059.001)", max_length=20)
    executor: str = Field(default="bash", description="실행기 타입 (bash, python 등)")
    command: str = Field(..., description="실행할 명령어", max_length=10000)
    target: Literal["victim", "attacker"] = Field(default="victim", description="공격 대상 (victim, attacker)")
    execution_mode: Optional[ExecutionMode] = Field(
        default=None,
        description="실행 모드 (미지정 시 자동 선택)",
    )
    expected_output: Optional[str] = Field(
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

    @model_validator(mode="before")
    @classmethod
    def _normalize_legacy_fields(cls, data: Any) -> Any:
        """Core 쪽 legacy 필드명(scenario_name/steps)을 호환한다."""
        if not isinstance(data, dict):
            return data

        normalized = dict(data)
        if "scenario" not in normalized and "scenario_name" in normalized:
            normalized["scenario"] = normalized["scenario_name"]
        if "tests" not in normalized and "steps" in normalized:
            normalized["tests"] = normalized["steps"]
        return normalized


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

    @model_validator(mode="before")
    @classmethod
    def _normalize_legacy_request_fields(cls, data: Any) -> Any:
        """Legacy 요청 필드(timeout/cleanup/execution_mode)를 현재 스키마로 정규화."""
        if not isinstance(data, dict):
            return data

        normalized = dict(data)
        options = dict(normalized.get("options") or {})

        # legacy 루트 옵션 호환
        if "timeout" in normalized and "timeout" not in options:
            options["timeout"] = normalized["timeout"]
        if "cleanup" in normalized and "cleanup" not in options:
            options["cleanup"] = normalized["cleanup"]
        if options:
            normalized["options"] = options

        # legacy 실행 모드 힌트를 step execution_mode로 반영
        legacy_mode = normalized.get("execution_mode")
        mapped_mode: Optional[ExecutionMode] = None
        if isinstance(legacy_mode, str):
            mode = legacy_mode.strip().lower()
            if mode in {"docker", "docker_only"}:
                mapped_mode = ExecutionMode.DOCKER
            elif mode in {"vm", "vm_only"}:
                mapped_mode = ExecutionMode.VM

        if mapped_mode is not None:
            playbook = normalized.get("playbook")
            if isinstance(playbook, dict):
                playbook_copy = dict(playbook)
                updated = False
                for step_key in ("tests", "steps"):
                    raw_steps = playbook_copy.get(step_key)
                    if not isinstance(raw_steps, list):
                        continue

                    converted_steps = []
                    for step in raw_steps:
                        if isinstance(step, dict):
                            step_copy = dict(step)
                            if step_copy.get("execution_mode") in (None, "", "auto"):
                                step_copy["execution_mode"] = mapped_mode.value
                            converted_steps.append(step_copy)
                        else:
                            converted_steps.append(step)
                    playbook_copy[step_key] = converted_steps
                    updated = True

                if updated:
                    normalized["playbook"] = playbook_copy

        return normalized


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
    finished_at: Optional[datetime] = None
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
