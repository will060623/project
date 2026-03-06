"""공격 시뮬레이터 예외 계층."""

# ruff: noqa: N818


class SimulatorException(Exception):
    """시뮬레이터 기본 예외."""


# ── Collector/Generator 관련 ──


class CollectorError(SimulatorException):
    """ATT&CK 데이터 수집 실패."""


class GenerationError(SimulatorException):
    """LLM 시나리오 생성 실패."""


class ConversionError(SimulatorException):
    """Playbook 변환 실패."""


# ── Execution 관련 ──


class ExecutionError(SimulatorException):
    """실행 관련 기본 예외."""


class ExecutionServiceUnavailable(ExecutionError):
    """실행 서비스에 접근할 수 없음."""


class ExecutionServiceTimeout(ExecutionError):
    """실행 시간 초과."""


class ExecutionServiceBusy(ExecutionError):
    """실행 서비스가 다른 작업 처리 중."""


class ExecutionServiceError(ExecutionError):
    """실행 서비스 일반 오류."""


# ── Docker 관련 ──


class DockerError(SimulatorException):
    """Docker 관련 기본 예외."""


class DockerImageNotFound(DockerError):
    """Docker 이미지를 찾을 수 없음."""


class DockerNetworkError(DockerError):
    """Docker 네트워크 오류."""


# ── VM 관련 ──


class VMError(SimulatorException):
    """VM 관련 기본 예외."""


class VMPoolExhausted(VMError):
    """사용 가능한 VM이 없음."""


class VMBootTimeout(VMError):
    """VM 부팅 시간 초과."""


class VMSnapshotError(VMError):
    """VM 스냅샷 오류."""


# ── 보안 관련 ──


class SecurityError(SimulatorException):
    """보안 규칙 위반."""


# ── 사용자 중단 ──


class AbortedByUser(SimulatorException):
    """사용자가 실행을 중단함."""
