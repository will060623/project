from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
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
    description: str
    technique: str  # "T1566.001 - Phishing: Spearphishing Attachment" 형식
    parameters: Dict[str, Any] = field(default_factory=dict)
    # 하위 호환성을 위해 유지
    stage: Optional[str] = None
    ttp_id: Optional[str] = None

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
class Scenario:
    """공격 시나리오"""
    scenario_name: str
    description: str
    steps: List[AttackStep]
    # 하위 호환성을 위해 유지
    name: Optional[str] = None
    objective: Optional[str] = None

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
