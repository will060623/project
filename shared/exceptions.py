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
