"""Execution Orchestrator — Playbook 파싱 → Safety Guard 검증 → Executor 실행.

스레드 안전: threading.Lock으로 _executions dict와 Docker 환경 lifecycle을 보호한다.
각 step 완료 시 중간 결과를 _executions에 반영하여 SSE 스트리밍이 실시간 진행 상황을 전달할 수 있다.
"""

from __future__ import annotations

import re
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import cast

import structlog
import yaml  # type: ignore[import-untyped]

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from common.config import DEFAULT_VARIABLES
from common.environment_profiles import (
    DEFAULT_DOCKER_PROFILE,
    DEFAULT_VM_PROFILE,
    default_binary_protections,
    default_web_surface,
    environment_facts_from_profile,
    load_environment_profile,
    resolve_environment_configuration,
)
from common.safety_guard import CommandVerdict, SafetyGuard
from common.target_catalog import (
    DEFAULT_DOCKER_TARGET_ID,
    resolve_target_configuration,
    target_facts_from_spec,
    validate_target_request,
)
from common.template_resolver import build_variable_context, resolve_command
from docker_executor.docker_executor import DockerExecutor
from orchestrator.selector import select_execution_mode
from shared.exceptions import DockerError
from shared.generation_contract import BinaryProtectionConfig, WebSurfaceConfig
from shared.models import (
    ExecuteRequest,
    ExecutionMode,
    ExecutionResult,
    ExecutionStatus,
    Playbook,
    StepResult,
    TestStep,
)
from vm_executor.vm_executor import VMExecutor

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
        self._docker_executor: DockerExecutor | None = None
        self._vm_executor: VMExecutor | None = None
        self._executions: dict[str, ExecutionResult] = {}
        self._lock = threading.Lock()
        self._env_lock = threading.RLock()
        self._vm_env_lock = threading.RLock()
        self._vm_step_lock = threading.RLock()
        self._active_executions = 0
        self._active_vm_executions = 0
        self._docker_environment_profile = DEFAULT_DOCKER_PROFILE.value
        self._docker_target_id = DEFAULT_DOCKER_TARGET_ID
        self._docker_web_surface = default_web_surface(DEFAULT_DOCKER_PROFILE.value)
        self._docker_binary_protections = default_binary_protections(DEFAULT_DOCKER_PROFILE.value)
        self._docker_observed_facts = environment_facts_from_profile(DEFAULT_DOCKER_PROFILE.value)
        self._docker_observed_facts.extend(target_facts_from_spec(DEFAULT_DOCKER_TARGET_ID))
        self._vm_environment_profile = DEFAULT_VM_PROFILE.value
        self._vm_web_surface = default_web_surface(DEFAULT_VM_PROFILE.value)
        self._vm_binary_protections = default_binary_protections(DEFAULT_VM_PROFILE.value)
        self._vm_observed_facts = environment_facts_from_profile(DEFAULT_VM_PROFILE.value)
        self._cancelled: set[str] = set()

    @property
    def docker_executor(self) -> DockerExecutor:
        """Docker Executor를 lazy-init으로 생성 (스레드 안전)."""
        with self._env_lock:
            if self._docker_executor is None:
                self._docker_executor = DockerExecutor()
            return self._docker_executor

    @property
    def vm_executor(self) -> VMExecutor:
        """VM Executor를 lazy-init으로 생성 (스레드 안전)."""
        with self._vm_env_lock:
            if self._vm_executor is None:
                self._vm_executor = VMExecutor()
            return self._vm_executor

    def _generate_exec_id(self) -> str:
        """충돌 없는 exec_id를 생성한다."""
        with self._lock:
            for _ in range(100):
                exec_id = str(uuid.uuid4())[:8]
                if exec_id not in self._executions:
                    return exec_id
            return str(uuid.uuid4())

    def get_execution(self, exec_id: str) -> ExecutionResult | None:
        """실행 결과를 조회한다 (스레드 안전).

        메모리에 없으면 파일 저장소에서 조회한다.
        """
        with self._lock:
            result = self._executions.get(exec_id)
            if result is not None:
                return result.model_copy(deep=True)
        # 메모리에 없으면 파일에서 로드 (evict된 오래된 결과)
        return self.load_result_from_file(exec_id)

    def cancel_execution(self, exec_id: str) -> str | None:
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
            results = {
                exec_id: result.model_copy(deep=True)
                for exec_id, result in self._executions.items()
            }

        log_dir = self._get_log_dir()
        if log_dir.exists():
            for log_path in log_dir.glob("*.json"):
                exec_id = log_path.stem
                if exec_id in results:
                    continue
                loaded = self.load_result_from_file(exec_id)
                if loaded is not None:
                    results[exec_id] = loaded

        return list(results.values())

    def _update_running_steps(self, exec_id: str, steps: list[StepResult]) -> None:
        """RUNNING 상태의 실행에 중간 step 결과를 반영한다 (SSE 스트리밍 지원)."""
        with self._lock:
            current = self._executions.get(exec_id)
            if current is not None and current.status == ExecutionStatus.RUNNING:
                self._executions[exec_id] = current.model_copy(update={"steps": list(steps)})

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
                    ExecutionStatus.COMPLETED,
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

    def _acquire_docker_env(self, profile: str | None = None) -> None:
        """Docker 환경을 사용하기 전에 호출. 필요 시 시작하고 레퍼런스를 증가시킨다."""
        with self._env_lock:
            requested_profile = resolve_environment_configuration(
                profile or self._docker_environment_profile
            )["profile"]
            self._active_executions += 1
            try:
                if not self.docker_executor.is_environment_running():
                    self.docker_executor.start_environment(requested_profile)
                self._docker_environment_profile = requested_profile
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

    def _acquire_vm_env(self, exec_id: str) -> None:
        """VM 환경을 사용하기 전에 호출. 필요 시 시작하고 레퍼런스를 증가시킨다."""
        with self._vm_env_lock:
            self._active_vm_executions += 1
            try:
                if not self.vm_executor.is_environment_running():
                    self.vm_executor.start_environment(exec_id=exec_id)
            except Exception:
                self._active_vm_executions -= 1
                raise

    def _release_vm_env(self, cleanup: bool) -> None:
        """VM 환경 사용 완료 시 호출. cleanup이 True이고 마지막 사용자면 정리한다."""
        with self._vm_env_lock:
            self._active_vm_executions = max(0, self._active_vm_executions - 1)
            if cleanup and self._active_vm_executions == 0:
                try:
                    self.vm_executor.stop_environment()
                    logger.info("vm_environment_cleaned_up")
                except Exception as e:
                    logger.warning("vm_cleanup_failed", error=str(e))

    def get_environment_summary(self) -> dict:
        """현재 Docker/VM 환경 profile과 fact snapshot을 반환한다."""
        try:
            running = self.docker_executor.is_environment_running()
        except Exception as exc:
            logger.warning("environment_status_check_failed", error=str(exc))
            running = False

        try:
            vm_running = self.vm_executor.is_environment_running()
        except Exception as exc:
            logger.warning("vm_environment_status_check_failed", error=str(exc))
            vm_running = False

        profile_name = resolve_environment_configuration(self._docker_environment_profile)[
            "profile"
        ]
        profile = load_environment_profile(profile_name)
        facts = list(self._docker_observed_facts)
        vm_profile_name = resolve_environment_configuration(self._vm_environment_profile)["profile"]
        vm_profile = load_environment_profile(vm_profile_name)
        vm_facts = list(self._vm_observed_facts)

        return {
            "environments": [
                {
                    "id": "docker-default",
                    "type": "docker",
                    "status": "running" if running else "stopped",
                    "profile": profile_name,
                    "target_id": self._docker_target_id,
                    "posture": profile.get("posture"),
                    "description": profile.get("description"),
                    "containers": [
                        "sim-attacker",
                        "sim-victim",
                        *(
                            ["sim-juice-shop"]
                            if self._docker_target_id == "juice_shop_admin"
                            else []
                        ),
                    ],
                    "network": "attack-net",
                    "web_surface": self._docker_web_surface.model_dump(
                        mode="json", exclude_none=True
                    ),
                    "binary_protections": {
                        "requested": self._docker_binary_protections.model_dump(
                            mode="json", exclude_none=True
                        ),
                        "observed": {
                            fact["key"]: fact["value"]
                            for fact in facts
                            if fact["key"] in {"aslr", "nx", "stack_canary", "pie", "relro"}
                        },
                    },
                    "facts": facts,
                    "target": {
                        "id": self._docker_target_id,
                        "type": next(
                            (fact["value"] for fact in facts if fact.get("key") == "target_type"),
                            None,
                        ),
                        "base_url": next(
                            (
                                fact["value"]
                                for fact in facts
                                if fact.get("key") == "target_base_url"
                            ),
                            None,
                        ),
                    },
                    "allowed_impact_scope": profile.get("allowed_impact_scope", []),
                    "restricted_paths": profile.get("restricted_paths", []),
                },
                {
                    "id": "vm-default",
                    "type": "vm",
                    "status": "running" if vm_running else "stopped",
                    "profile": vm_profile_name,
                    "posture": vm_profile.get("posture"),
                    "description": vm_profile.get("description"),
                    "ssh_port": getattr(self.vm_executor, "_ssh_port", 2222),
                    "web_surface": self._vm_web_surface.model_dump(mode="json", exclude_none=True),
                    "binary_protections": {
                        "requested": self._vm_binary_protections.model_dump(
                            mode="json", exclude_none=True
                        ),
                        "observed": {
                            fact["key"]: fact["value"]
                            for fact in vm_facts
                            if fact["key"] in {"aslr", "nx", "stack_canary", "pie", "relro"}
                        },
                    },
                    "facts": vm_facts,
                    "allowed_impact_scope": vm_profile.get("allowed_impact_scope", []),
                    "restricted_paths": vm_profile.get("restricted_paths", []),
                },
            ],
        }

    def setup_environment(
        self,
        profile: str | None = None,
        web_surface: WebSurfaceConfig | None = None,
        binary_protections: BinaryProtectionConfig | None = None,
        target_id: str | None = None,
    ) -> None:
        """외부 요청으로 Docker/VM 환경을 시작한다.

        레퍼런스 카운팅에 참여하여 cleanup=True 실행이 환경을 파괴하지 않도록 한다.
        teardown_environment()로 명시적으로 해제해야 한다.
        """
        runtime_hint = "vm" if str(profile or "").startswith("vm_") else "docker"

        if runtime_hint == "vm":
            resolved = resolve_environment_configuration(
                profile or DEFAULT_VM_PROFILE.value,
                web_surface=web_surface,
                binary_protections=binary_protections,
            )
            runtime = cast(str, resolved["runtime"])
            requested_profile = cast(str, resolved["profile"])
        else:
            resolved_target = resolve_target_configuration(target_id, runtime="docker")
            requested_target_id = cast(str, resolved_target["id"])

            if requested_target_id == DEFAULT_DOCKER_TARGET_ID:
                resolved = resolve_environment_configuration(
                    profile or DEFAULT_DOCKER_PROFILE.value,
                    web_surface=web_surface,
                    binary_protections=binary_protections,
                )
                runtime = cast(str, resolved["runtime"])
                requested_profile = cast(str, resolved["profile"])
            else:
                requested_profile = cast(
                    str,
                    resolve_environment_configuration(profile or DEFAULT_DOCKER_PROFILE.value)[
                        "profile"
                    ],
                )
                profile_data = load_environment_profile(requested_profile)
                resolved = {
                    "profile": requested_profile,
                    "runtime": "docker",
                    "posture": profile_data.get("posture"),
                    "description": profile_data.get("description"),
                    "web_surface": web_surface or WebSurfaceConfig(),
                    "binary_protections": binary_protections or BinaryProtectionConfig(),
                }
                validate_target_request(
                    resolved_target,
                    web_surface=cast(WebSurfaceConfig, resolved["web_surface"]),
                    binary_protections=cast(BinaryProtectionConfig, resolved["binary_protections"]),
                )
                runtime = "docker"

        if runtime == "docker":
            resolved_target = resolve_target_configuration(target_id, runtime="docker")
            requested_target_id = cast(str, resolved_target["id"])
        else:
            requested_target_id = self._docker_target_id

        if runtime == "docker":
            with self._env_lock:
                running = self.docker_executor.is_environment_running()
                if running and (
                    self._docker_environment_profile != requested_profile
                    or self._docker_target_id != requested_target_id
                ):
                    if self._active_executions > 0:
                        raise DockerError(
                            "활성 실행 또는 setup 참조가 있어 profile/target을 변경할 수 없습니다."
                        )
                    self.docker_executor.stop_environment()
                self._docker_environment_profile = requested_profile
                self._docker_target_id = requested_target_id
            self._acquire_docker_env(requested_profile)
            observed = self.docker_executor.apply_environment_configuration(
                web_surface=cast(WebSurfaceConfig, resolved["web_surface"]),
                binary_protections=cast(BinaryProtectionConfig, resolved["binary_protections"]),
                target_id=requested_target_id,
            )
            with self._env_lock:
                self._docker_web_surface = cast(WebSurfaceConfig, resolved["web_surface"])
                self._docker_binary_protections = cast(
                    BinaryProtectionConfig, resolved["binary_protections"]
                )
                self._docker_observed_facts = observed
            return

        with self._vm_env_lock:
            running = self.vm_executor.is_environment_running()
            if running and self._vm_environment_profile != requested_profile:
                if self._active_vm_executions > 0:
                    raise DockerError(
                        "활성 VM 실행 또는 setup 참조가 있어 profile을 변경할 수 없습니다."
                    )
                self.vm_executor.stop_environment()
                running = False
            self._vm_environment_profile = requested_profile
            setup_exec_id = (
                self.vm_executor._exec_id
                if running and self.vm_executor._exec_id
                else f"vm-setup-{str(uuid.uuid4())[:8]}"
            )
        self._acquire_vm_env(setup_exec_id)
        observed = self.vm_executor.apply_environment_configuration(
            web_surface=cast(WebSurfaceConfig, resolved["web_surface"]),
            binary_protections=cast(BinaryProtectionConfig, resolved["binary_protections"]),
        )
        with self._vm_env_lock:
            self._vm_web_surface = cast(WebSurfaceConfig, resolved["web_surface"])
            self._vm_binary_protections = cast(
                BinaryProtectionConfig, resolved["binary_protections"]
            )
            self._vm_observed_facts = observed

    def teardown_environment(self, env_id: str = "docker-default") -> None:
        """외부 요청으로 Docker/VM 환경을 정리한다.

        활성 실행이 있으면 DockerError를 발생시킨다 (수동 setup의 참조 1건 제외).
        """
        if env_id == "vm-default":
            with self._vm_env_lock:
                if self._active_vm_executions > 1:
                    raise DockerError(
                        f"활성 VM 실행 {self._active_vm_executions - 1}건이 있어 환경을 삭제할 수 없습니다."
                    )
                prev_count = self._active_vm_executions
                self._active_vm_executions = max(0, self._active_vm_executions - 1)
                try:
                    self.vm_executor.stop_environment()
                except Exception:
                    if prev_count > 0:
                        self._active_vm_executions += 1
                    raise
            return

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
        exec_id, playbook, started_at, running_result = self._create_running_execution(request)
        try:
            return self._execute_with_registered_id(
                exec_id=exec_id,
                request=request,
                playbook=playbook,
                started_at=started_at,
            )
        except Exception as e:
            return self._finalize_unexpected_failure(
                exec_id=exec_id,
                playbook=playbook,
                started_at=started_at,
                steps=[],
                error=e,
            )

    def start_execution(self, request: ExecuteRequest) -> ExecutionResult:
        """실행을 백그라운드에서 시작하고 RUNNING 상태를 즉시 반환한다."""
        exec_id, playbook, started_at, running_result = self._create_running_execution(request)
        worker = threading.Thread(
            target=self._execute_background,
            kwargs={
                "exec_id": exec_id,
                "request": request,
                "playbook": playbook,
                "started_at": started_at,
            },
            name=f"execution-{exec_id[:8]}",
            daemon=True,
        )
        worker.start()
        return running_result.model_copy(deep=True)

    def _create_running_execution(
        self,
        request: ExecuteRequest,
    ) -> tuple[str, Playbook, datetime, ExecutionResult]:
        """RUNNING 상태의 실행 레코드를 생성하고 등록한다."""
        exec_id = self._generate_exec_id()
        playbook = request.playbook
        started_at = datetime.now(timezone.utc)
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
        return exec_id, playbook, started_at, running_result

    def _execute_with_registered_id(
        self,
        *,
        exec_id: str,
        request: ExecuteRequest,
        playbook: Playbook,
        started_at: datetime,
    ) -> ExecutionResult:
        """이미 등록된 exec_id를 사용해 동기 실행을 완료한다."""
        steps: list[StepResult] = []
        all_success = True
        return self._execute_inner(exec_id, request, playbook, started_at, steps, all_success)

    def _execute_background(
        self,
        *,
        exec_id: str,
        request: ExecuteRequest,
        playbook: Playbook,
        started_at: datetime,
    ) -> None:
        """백그라운드 스레드에서 실행을 완료한다."""
        try:
            self._execute_with_registered_id(
                exec_id=exec_id,
                request=request,
                playbook=playbook,
                started_at=started_at,
            )
        except Exception as e:
            self._finalize_unexpected_failure(
                exec_id=exec_id,
                playbook=playbook,
                started_at=started_at,
                steps=[],
                error=e,
            )

    def _finalize_unexpected_failure(
        self,
        *,
        exec_id: str,
        playbook: Playbook,
        started_at: datetime,
        steps: list[StepResult],
        error: Exception,
    ) -> ExecutionResult:
        """예상치 못한 예외로 RUNNING이 고착되지 않도록 FAILED로 마감한다."""
        logger.error("execute_unexpected_error", exec_id=exec_id, error=str(error))
        finished_at = datetime.now(timezone.utc)
        with self._lock:
            result = ExecutionResult(
                exec_id=exec_id,
                scenario=playbook.scenario,
                status=ExecutionStatus.FAILED,
                started_at=started_at,
                finished_at=finished_at,
                steps=steps,
                total_duration_seconds=round((finished_at - started_at).total_seconds(), 2),
            )
            self._executions[exec_id] = result
            self._cancelled.discard(exec_id)
        self._evict_old_executions()
        self._persist_result(result)
        return result

    def _resolve_playbook_commands(
        self,
        playbook: Playbook,
        request_variables: dict[str, str],
    ) -> list[TestStep]:
        """Playbook의 모든 step 명령어에서 {{VAR}} 템플릿을 치환한다.

        원본 TestStep을 변경하지 않고 새 리스트를 반환한다.

        Args:
            playbook: 원본 Playbook.
            request_variables: 요청 레벨 변수 오버라이드.

        Returns:
            치환된 TestStep 리스트.

        Raises:
            ValueError: 미해결 변수가 발견된 경우.
        """
        variables = build_variable_context(
            defaults=DEFAULT_VARIABLES,
            playbook_vars=playbook.variables,
            request_vars=request_variables,
        )

        resolved_steps = []
        all_unresolved: list[tuple[int, str, list[str]]] = []
        total_subs = 0

        for i, step in enumerate(playbook.tests):
            result = resolve_command(step.command, variables)

            if result.unresolved:
                all_unresolved.append((i, step.technique, result.unresolved))

            if result.substitutions:
                total_subs += len(result.substitutions)

            update_fields: dict = {"command": result.resolved_command}

            # expected_output에도 템플릿 변수가 있으면 치환
            if step.expected_output:
                eo_result = resolve_command(step.expected_output, variables)
                update_fields["expected_output"] = eo_result.resolved_command
                if eo_result.substitutions:
                    total_subs += len(eo_result.substitutions)

            resolved_step = step.model_copy(update=update_fields)
            resolved_steps.append(resolved_step)

        if all_unresolved:
            details = "; ".join(
                f"step[{idx}]({tech}): {', '.join(vars_)}" for idx, tech, vars_ in all_unresolved
            )
            raise ValueError(f"미해결 템플릿 변수: {details}")

        if total_subs > 0:
            logger.info(
                "template_variables_resolved",
                total_substitutions=total_subs,
            )

        return resolved_steps

    def _determine_required_environments(
        self,
        resolved_tests: list[TestStep],
    ) -> tuple[bool, bool]:
        """실행 step 기준으로 Docker/VM 환경 필요 여부를 계산한다."""
        needs_docker = False
        needs_vm = False
        for step in resolved_tests:
            mode = select_execution_mode(
                technique=step.technique,
                command=step.command,
                explicit_mode=step.execution_mode,
            )
            safety_result = self._safety_guard.check(step.command, mode.value)
            if mode == ExecutionMode.DOCKER:
                if safety_result.verdict not in (
                    CommandVerdict.BLOCK,
                    CommandVerdict.WARN_VM_ONLY,
                ):
                    needs_docker = True
            elif mode == ExecutionMode.VM and safety_result.verdict != CommandVerdict.BLOCK:
                needs_vm = True
        return needs_docker, needs_vm

    def preflight_check(self, request: ExecuteRequest) -> list[dict[str, str]]:
        """실행 전 환경 준비 상태를 점검하고 이슈 목록을 반환한다."""
        issues: list[dict[str, str]] = []

        try:
            resolved_tests = self._resolve_playbook_commands(
                request.playbook,
                request.variables,
            )
        except ValueError as e:
            issues.append(
                {
                    "code": "UNRESOLVED_TEMPLATE_VARIABLES",
                    "mode": "common",
                    "message": str(e),
                }
            )
            return issues

        needs_docker, needs_vm = self._determine_required_environments(resolved_tests)

        if needs_docker:
            try:
                self.docker_executor.validate_runtime_readiness()
            except Exception as e:
                issues.append(
                    {
                        "code": "DOCKER_NOT_READY",
                        "mode": "docker",
                        "message": str(e),
                    }
                )

        if needs_vm:
            try:
                vm_issues = self.vm_executor.collect_readiness_issues()
                for message in vm_issues:
                    issues.append(
                        {
                            "code": "VM_NOT_READY",
                            "mode": "vm",
                            "message": message,
                        }
                    )
            except Exception as e:
                issues.append(
                    {
                        "code": "VM_NOT_READY",
                        "mode": "vm",
                        "message": f"VM readiness 점검 실패: {e}",
                    }
                )

        return issues

    def _execute_inner(
        self,
        exec_id: str,
        request: ExecuteRequest,
        playbook: Playbook,
        started_at: datetime,
        steps: list[StepResult],
        all_success: bool,
    ) -> ExecutionResult:
        """실제 실행 로직 (execute에서 분리하여 예외 안전성 보장)."""

        # 템플릿 변수 치환 (치환 → Safety Guard → 실행 순서)
        resolved_tests = self._resolve_playbook_commands(playbook, request.variables)
        needs_docker, needs_vm = self._determine_required_environments(resolved_tests)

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
                    total_duration_seconds=round((finished_at - started_at).total_seconds(), 2),
                )
                with self._lock:
                    self._executions[exec_id] = result
                    self._cancelled.discard(exec_id)
                self._evict_old_executions()
                self._persist_result(result)
                return result

        # VM 환경 시작 (필요 시)
        if needs_vm:
            try:
                self._acquire_vm_env(exec_id)
            except Exception as e:
                steps.append(
                    StepResult(
                        technique="SETUP",
                        command="qemu-system-x86_64 (VM 시작)",
                        execution_mode=ExecutionMode.VM,
                        status=ExecutionStatus.FAILED,
                        error=str(e),
                    )
                )
                # VM 실패해도 Docker step은 실행 가능 — needs_vm만 해제
                needs_vm = False
                logger.warning("vm_setup_failed", exec_id=exec_id, error=str(e))

        try:
            # 각 단계 실행
            playbook_deadline = time.monotonic() + request.options.timeout
            per_step_timeout = max(30, request.options.timeout // max(len(resolved_tests), 1))

            for step in resolved_tests:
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
                    if mode == ExecutionMode.VM:
                        # VM 모드에서는 VM 전용 명령어 허용 (ALLOW로 처리)
                        pass
                    else:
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
                    step_result = self.docker_executor.execute_step(step, timeout=step_timeout)
                elif mode == ExecutionMode.VM:
                    # 단일 VM 환경 공유 시 동시 step 실행으로 인한 상태 간섭을 방지한다.
                    with self._vm_step_lock:
                        if not needs_vm or not self.vm_executor.is_environment_running():
                            step_result = StepResult(
                                technique=step.technique,
                                command=step.command,
                                execution_mode=ExecutionMode.VM,
                                status=ExecutionStatus.FAILED,
                                error="VM 환경이 실행 중이 아님 (시작 실패 또는 미지원)",
                            )
                        else:
                            step_result = self.vm_executor.execute_step(step, timeout=step_timeout)
                else:
                    step_result = StepResult(
                        technique=step.technique,
                        command=step.command,
                        execution_mode=mode,
                        status=ExecutionStatus.FAILED,
                        error=f"지원하지 않는 실행 모드: {mode.value}",
                    )

                # expected_output 검증: exit 0이어도 출력이 기대 패턴과 불일치하면 FAILED
                if step.expected_output and step_result.status == ExecutionStatus.SUCCESS:
                    try:
                        if not re.search(step.expected_output, step_result.output):
                            step_result = StepResult(
                                technique=step_result.technique,
                                command=step_result.command,
                                execution_mode=step_result.execution_mode,
                                status=ExecutionStatus.FAILED,
                                output=step_result.output,
                                error=f"출력 검증 실패: 패턴 '{step.expected_output}'이 출력에서 매칭되지 않음",
                                duration_seconds=step_result.duration_seconds,
                            )
                            logger.warning(
                                "expected_output_mismatch",
                                technique=step.technique,
                                pattern=step.expected_output,
                            )
                    except re.error as e:
                        step_result = StepResult(
                            technique=step_result.technique,
                            command=step_result.command,
                            execution_mode=step_result.execution_mode,
                            status=ExecutionStatus.FAILED,
                            output=step_result.output,
                            error=f"출력 검증 정규식 오류: {e}",
                            duration_seconds=step_result.duration_seconds,
                        )

                steps.append(step_result)
                self._update_running_steps(exec_id, steps)
                if step_result.status != ExecutionStatus.SUCCESS:
                    all_success = False

        finally:
            # 레퍼런스 카운팅으로 안전한 환경 정리
            if needs_vm:
                self._release_vm_env(cleanup=request.options.cleanup)
            if needs_docker:
                self._release_docker_env(cleanup=request.options.cleanup)

        # 최종 결과 구성 및 원자적 저장 (단일 lock scope로 TOCTOU 방지)
        finished_at = datetime.now(timezone.utc)

        with self._lock:
            was_cancelled = exec_id in self._cancelled
            if was_cancelled:
                final_status = ExecutionStatus.CANCELLED
            else:
                final_status = ExecutionStatus.SUCCESS if all_success else ExecutionStatus.FAILED

            result = ExecutionResult(
                exec_id=exec_id,
                scenario=playbook.scenario,
                status=final_status,
                started_at=started_at,
                finished_at=finished_at,
                steps=steps,
                total_duration_seconds=round((finished_at - started_at).total_seconds(), 2),
            )
            self._executions[exec_id] = result
            self._cancelled.discard(exec_id)

        self._evict_old_executions()

        # 실행 결과를 JSON 파일로 영속 저장 (Dashboard, 이력 조회용)
        self._persist_result(result)

        logger.info(
            "execution_finished",
            exec_id=exec_id,
            status=result.status.value,
            duration=result.total_duration_seconds,
        )

        return result

    @staticmethod
    def _get_log_dir() -> Path:
        """로그 저장 디렉토리 경로를 반환한다."""
        return Path(__file__).resolve().parents[2] / "data" / "logs"

    def _persist_result(self, result: ExecutionResult) -> None:
        """실행 결과를 JSON 파일로 저장한다.

        I/O 실패 시 로그만 남기고 실행 결과 반환에는 영향을 주지 않는다.
        """
        try:
            log_dir = self._get_log_dir()
            log_dir.mkdir(parents=True, exist_ok=True)
            log_path = log_dir / f"{result.exec_id}.json"
            log_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
            logger.info("result_persisted", exec_id=result.exec_id, path=str(log_path))
        except Exception as e:
            logger.warning("result_persist_failed", exec_id=result.exec_id, error=str(e))

    @classmethod
    def load_result_from_file(cls, exec_id: str) -> ExecutionResult | None:
        """파일에서 실행 결과를 로드한다.

        Args:
            exec_id: 실행 ID.

        Returns:
            ExecutionResult 또는 None (파일 없음/파싱 실패).
        """
        log_path = cls._get_log_dir() / f"{exec_id}.json"
        if not log_path.exists():
            return None
        try:
            return ExecutionResult.model_validate_json(log_path.read_text(encoding="utf-8"))
        except Exception as e:
            logger.warning("result_load_failed", exec_id=exec_id, error=str(e))
            return None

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
            raise ValueError(f"잘못된 Playbook YAML: dict 타입이어야 하지만 {type(data).__name__}")
        return Playbook(**data)
