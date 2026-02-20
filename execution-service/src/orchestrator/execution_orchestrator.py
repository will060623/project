"""Execution Orchestrator — Playbook 파싱 → Safety Guard 검증 → Executor 실행.

스레드 안전: threading.Lock으로 _executions dict와 Docker 환경 lifecycle을 보호한다.
각 step 완료 시 중간 결과를 _executions에 반영하여 SSE 스트리밍이 실시간 진행 상황을 전달할 수 있다.
"""

from __future__ import annotations

import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import structlog
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from shared.exceptions import DockerError
from shared.models import (
    ExecuteRequest,
    ExecutionMode,
    ExecutionResult,
    ExecutionStatus,
    Playbook,
    StepResult,
)

from common.safety_guard import CommandVerdict, SafetyGuard
from docker_executor.docker_executor import DockerExecutor
from orchestrator.selector import select_execution_mode

logger = structlog.get_logger(__name__)


class ExecutionOrchestrator:
    """Playbook 실행을 오케스트레이션하는 메인 컨트롤러.

    스레드 안전성:
    - _lock: _executions dict 접근을 보호
    - _env_lock: Docker 환경 lifecycle (start/stop) 직렬화
    - _active_executions: 현재 Docker 환경을 사용 중인 실행 수 (레퍼런스 카운팅)
    - 각 step 완료 시 중간 결과를 _executions에 반영 (SSE 스트리밍 지원)
    """

    _MAX_STORED_EXECUTIONS = 1000

    def __init__(self) -> None:
        self._safety_guard = SafetyGuard()
        self._docker_executor: Optional[DockerExecutor] = None
        self._executions: dict[str, ExecutionResult] = {}
        self._lock = threading.Lock()
        self._env_lock = threading.RLock()
        self._active_executions = 0
        self._cancelled: set[str] = set()

    @property
    def docker_executor(self) -> DockerExecutor:
        """Docker Executor를 lazy-init으로 생성 (스레드 안전)."""
        with self._env_lock:
            if self._docker_executor is None:
                self._docker_executor = DockerExecutor()
            return self._docker_executor

    def _generate_exec_id(self) -> str:
        """충돌 없는 exec_id를 생성한다."""
        with self._lock:
            for _ in range(100):
                exec_id = str(uuid.uuid4())[:8]
                if exec_id not in self._executions:
                    return exec_id
            return str(uuid.uuid4())

    def get_execution(self, exec_id: str) -> Optional[ExecutionResult]:
        """실행 결과를 조회한다 (스레드 안전)."""
        with self._lock:
            result = self._executions.get(exec_id)
            if result is not None:
                return result.model_copy(deep=True)
            return None

    def cancel_execution(self, exec_id: str) -> Optional[str]:
        """실행을 취소한다.

        Args:
            exec_id: 취소할 실행 ID.

        Returns:
            "ok"면 취소 성공, "completed"면 이미 완료, None이면 ID 없음.
        """
        with self._lock:
            result = self._executions.get(exec_id)
            if result is None:
                return None
            if result.status == ExecutionStatus.RUNNING:
                self._cancelled.add(exec_id)
                return "ok"
            return "completed"

    def list_executions(self) -> list[ExecutionResult]:
        """모든 실행 결과를 조회한다."""
        with self._lock:
            return [r.model_copy(deep=True) for r in self._executions.values()]

    def _update_running_steps(
        self, exec_id: str, steps: list[StepResult]
    ) -> None:
        """RUNNING 상태의 실행에 중간 step 결과를 반영한다 (SSE 스트리밍 지원)."""
        with self._lock:
            current = self._executions.get(exec_id)
            if current is not None and current.status == ExecutionStatus.RUNNING:
                self._executions[exec_id] = current.model_copy(
                    update={"steps": list(steps)}
                )

    def _evict_old_executions(self) -> None:
        """_executions이 _MAX_STORED_EXECUTIONS를 초과하면 오래된 완료 항목을 제거한다."""
        with self._lock:
            if len(self._executions) <= self._MAX_STORED_EXECUTIONS:
                return
            completed = [
                (eid, r)
                for eid, r in self._executions.items()
                if r.status
                in (
                    ExecutionStatus.SUCCESS,
                    ExecutionStatus.FAILED,
                    ExecutionStatus.TIMEOUT,
                    ExecutionStatus.CANCELLED,
                )
            ]
            completed.sort(key=lambda x: x[1].started_at)
            to_remove = len(self._executions) - self._MAX_STORED_EXECUTIONS
            for eid, _ in completed[:to_remove]:
                del self._executions[eid]
                self._cancelled.discard(eid)

    def _acquire_docker_env(self) -> None:
        """Docker 환경을 사용하기 전에 호출. 필요 시 시작하고 레퍼런스를 증가시킨다."""
        with self._env_lock:
            self._active_executions += 1
            try:
                if not self.docker_executor.is_environment_running():
                    self.docker_executor.start_environment()
            except Exception:
                self._active_executions -= 1
                raise

    def _release_docker_env(self, cleanup: bool) -> None:
        """Docker 환경 사용 완료 시 호출. cleanup이 True이고 마지막 사용자면 정리한다."""
        with self._env_lock:
            self._active_executions = max(0, self._active_executions - 1)
            if cleanup and self._active_executions == 0:
                try:
                    self.docker_executor.stop_environment()
                    logger.info("docker_environment_cleaned_up")
                except Exception as e:
                    logger.warning("cleanup_failed", error=str(e))

    def setup_environment(self) -> None:
        """외부 요청으로 Docker 환경을 시작한다.

        레퍼런스 카운팅에 참여하여 cleanup=True 실행이 환경을 파괴하지 않도록 한다.
        teardown_environment()로 명시적으로 해제해야 한다.
        """
        self._acquire_docker_env()

    def teardown_environment(self) -> None:
        """외부 요청으로 Docker 환경을 정리한다.

        활성 실행이 있으면 DockerError를 발생시킨다 (수동 setup의 참조 1건 제외).
        """
        with self._env_lock:
            if self._active_executions > 1:
                raise DockerError(
                    f"활성 실행 {self._active_executions - 1}건이 있어 환경을 삭제할 수 없습니다."
                )
            prev_count = self._active_executions
            self._active_executions = max(0, self._active_executions - 1)
            try:
                self.docker_executor.stop_environment()
            except Exception:
                # 실제로 감소시킨 경우에만 롤백 (phantom reference 방지)
                if prev_count > 0:
                    self._active_executions += 1
                raise

    def execute(self, request: ExecuteRequest) -> ExecutionResult:
        """Playbook을 실행한다.

        Args:
            request: 실행 요청.

        Returns:
            ExecutionResult: 실행 결과.
        """
        exec_id = self._generate_exec_id()
        playbook = request.playbook
        started_at = datetime.now(timezone.utc)

        # RUNNING 상태를 즉시 저장 (status 조회 가능하도록)
        running_result = ExecutionResult(
            exec_id=exec_id,
            scenario=playbook.scenario,
            status=ExecutionStatus.RUNNING,
            started_at=started_at,
        )
        with self._lock:
            self._executions[exec_id] = running_result

        logger.info(
            "execution_started",
            exec_id=exec_id,
            scenario=playbook.scenario,
            total_steps=len(playbook.tests),
        )

        steps: list[StepResult] = []
        all_success = True

        try:
            return self._execute_inner(
                exec_id, request, playbook, started_at, steps, all_success
            )
        except Exception as e:
            # 사전 검사 등에서 예기치 않은 예외 발생 시 RUNNING 상태를 FAILED로 전환
            logger.error("execute_unexpected_error", exec_id=exec_id, error=str(e))
            finished_at = datetime.now(timezone.utc)
            with self._lock:
                result = ExecutionResult(
                    exec_id=exec_id,
                    scenario=playbook.scenario,
                    status=ExecutionStatus.FAILED,
                    started_at=started_at,
                    finished_at=finished_at,
                    steps=steps,
                    total_duration_seconds=round(
                        (finished_at - started_at).total_seconds(), 2
                    ),
                )
                self._executions[exec_id] = result
                self._cancelled.discard(exec_id)
            self._evict_old_executions()
            return result

    def _execute_inner(
        self,
        exec_id: str,
        request: ExecuteRequest,
        playbook: "Playbook",
        started_at: datetime,
        steps: list[StepResult],
        all_success: bool,
    ) -> ExecutionResult:
        """실제 실행 로직 (execute에서 분리하여 예외 안전성 보장)."""
        needs_docker = False
        for step in playbook.tests:
            mode = select_execution_mode(
                technique=step.technique,
                command=step.command,
                explicit_mode=step.execution_mode,
            )
            if mode == ExecutionMode.DOCKER:
                # Safety Guard 사전 검사: 실제 실행될 step이 있는지 확인
                safety_result = self._safety_guard.check(step.command, mode.value)
                if safety_result.verdict not in (
                    CommandVerdict.BLOCK,
                    CommandVerdict.WARN_VM_ONLY,
                ):
                    needs_docker = True
                    break

        # Docker 환경 시작 (필요 시, 레퍼런스 카운팅)
        if needs_docker:
            try:
                self._acquire_docker_env()
            except Exception as e:
                steps.append(
                    StepResult(
                        technique="SETUP",
                        command="docker-compose up -d",
                        execution_mode=ExecutionMode.DOCKER,
                        status=ExecutionStatus.FAILED,
                        error=str(e),
                    )
                )
                finished_at = datetime.now(timezone.utc)
                result = ExecutionResult(
                    exec_id=exec_id,
                    scenario=playbook.scenario,
                    status=ExecutionStatus.FAILED,
                    started_at=started_at,
                    finished_at=finished_at,
                    steps=steps,
                    total_duration_seconds=round(
                        (finished_at - started_at).total_seconds(), 2
                    ),
                )
                with self._lock:
                    self._executions[exec_id] = result
                    self._cancelled.discard(exec_id)
                self._evict_old_executions()
                return result

        try:
            # 각 단계 실행
            playbook_deadline = time.monotonic() + request.options.timeout
            per_step_timeout = max(
                30, request.options.timeout // max(len(playbook.tests), 1)
            )

            for step in playbook.tests:
                mode = select_execution_mode(
                    technique=step.technique,
                    command=step.command,
                    explicit_mode=step.execution_mode,
                )

                # 취소 확인
                with self._lock:
                    is_cancelled = exec_id in self._cancelled
                if is_cancelled:
                    step_result = StepResult(
                        technique=step.technique,
                        command=step.command,
                        execution_mode=mode,
                        status=ExecutionStatus.CANCELLED,
                        error="사용자에 의해 취소됨",
                    )
                    steps.append(step_result)
                    self._update_running_steps(exec_id, steps)
                    all_success = False
                    break

                # 전체 playbook timeout 확인
                remaining = playbook_deadline - time.monotonic()
                if remaining <= 0:
                    step_result = StepResult(
                        technique=step.technique,
                        command=step.command,
                        execution_mode=mode,
                        status=ExecutionStatus.TIMEOUT,
                        error="전체 Playbook 타임아웃 초과",
                    )
                    steps.append(step_result)
                    self._update_running_steps(exec_id, steps)
                    all_success = False
                    logger.warning(
                        "playbook_timeout",
                        technique=step.technique,
                        timeout=request.options.timeout,
                    )
                    break

                # Safety Guard 검증
                safety_result = self._safety_guard.check(step.command, mode.value)

                if safety_result.verdict == CommandVerdict.BLOCK:
                    step_result = StepResult(
                        technique=step.technique,
                        command=step.command,
                        execution_mode=mode,
                        status=ExecutionStatus.BLOCKED,
                        error=safety_result.reason,
                    )
                    steps.append(step_result)
                    self._update_running_steps(exec_id, steps)
                    all_success = False
                    logger.warning(
                        "step_blocked",
                        technique=step.technique,
                        reason=safety_result.reason,
                    )
                    continue

                if safety_result.verdict == CommandVerdict.WARN_VM_ONLY:
                    step_result = StepResult(
                        technique=step.technique,
                        command=step.command,
                        execution_mode=mode,
                        status=ExecutionStatus.BLOCKED,
                        error=safety_result.reason,
                    )
                    steps.append(step_result)
                    self._update_running_steps(exec_id, steps)
                    all_success = False
                    logger.warning(
                        "step_vm_only_warning",
                        technique=step.technique,
                        reason=safety_result.reason,
                    )
                    continue

                # 실행 (남은 시간과 per-step timeout 중 작은 값 사용)
                step_timeout = max(1, min(per_step_timeout, int(remaining)))
                if mode == ExecutionMode.DOCKER:
                    # Docker client timeout보다 짧게 캡하여 API 연결 끊김 방지
                    from docker_executor.docker_executor import (
                        _DOCKER_CLIENT_TIMEOUT,
                    )

                    step_timeout = max(1, min(step_timeout, _DOCKER_CLIENT_TIMEOUT - 10))
                    step_result = self.docker_executor.execute_step(
                        step, timeout=step_timeout
                    )
                else:
                    # VM Executor는 아직 미구현
                    step_result = StepResult(
                        technique=step.technique,
                        command=step.command,
                        execution_mode=ExecutionMode.VM,
                        status=ExecutionStatus.FAILED,
                        error="VM Executor 미구현",
                    )

                steps.append(step_result)
                self._update_running_steps(exec_id, steps)
                if step_result.status != ExecutionStatus.SUCCESS:
                    all_success = False

        finally:
            # 레퍼런스 카운팅으로 안전한 환경 정리
            if needs_docker:
                self._release_docker_env(cleanup=request.options.cleanup)

        # 최종 결과 구성 및 원자적 저장 (단일 lock scope로 TOCTOU 방지)
        finished_at = datetime.now(timezone.utc)

        with self._lock:
            was_cancelled = exec_id in self._cancelled
            if was_cancelled:
                final_status = ExecutionStatus.CANCELLED
            else:
                final_status = (
                    ExecutionStatus.SUCCESS if all_success else ExecutionStatus.FAILED
                )

            result = ExecutionResult(
                exec_id=exec_id,
                scenario=playbook.scenario,
                status=final_status,
                started_at=started_at,
                finished_at=finished_at,
                steps=steps,
                total_duration_seconds=round(
                    (finished_at - started_at).total_seconds(), 2
                ),
            )
            self._executions[exec_id] = result
            self._cancelled.discard(exec_id)

        self._evict_old_executions()

        logger.info(
            "execution_finished",
            exec_id=exec_id,
            status=result.status.value,
            duration=result.total_duration_seconds,
        )

        return result

    @staticmethod
    def load_playbook_from_yaml(path: str) -> Playbook:
        """YAML 파일에서 Playbook을 로드한다.

        Args:
            path: YAML 파일 경로.

        Returns:
            Playbook 객체.

        Raises:
            ValueError: YAML 내용이 dict가 아닌 경우.
        """
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if not isinstance(data, dict):
            raise ValueError(
                f"잘못된 Playbook YAML: dict 타입이어야 하지만 {type(data).__name__}"
            )
        return Playbook(**data)
