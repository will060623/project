"""Docker Executor — Docker SDK로 attacker/victim 컨테이너를 제어하여 공격 실행."""

from __future__ import annotations

import os
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any, cast

import docker as docker_module  # type: ignore[import-untyped]
import structlog

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from shared.exceptions import DockerError
from shared.generation_contract import EnvironmentProfile
from shared.models import ExecutionMode, ExecutionStatus, StepResult, TestStep

logger = structlog.get_logger(__name__)
docker = cast(Any, docker_module)

# docker-compose에서 생성하는 컨테이너/네트워크 이름
ATTACKER_CONTAINER = "sim-attacker"
VICTIM_CONTAINER = "sim-victim"
COMPOSE_DIR = str(Path(__file__).resolve().parents[2] / "docker")
_DOCKER_CLIENT_TIMEOUT = 300  # Docker API 타임아웃 (초)
_MAX_OUTPUT_BYTES = 1_048_576  # 출력 최대 크기 (1MB)
_HOST_TIMEOUT_GRACE = 10  # 호스트 측 타임아웃 추가 여유 (초)
_CONTAINER_START_TIMEOUT = 60  # compose up 이후 컨테이너 running 대기 (초)
_SERVICE_READY_TIMEOUT = 60  # 컨테이너 내부 서비스(HTTP/SSH) 준비 대기 (초)
_SERVICE_READY_POLL_INTERVAL = 1  # readiness polling 간격 (초)


class DockerExecutor:
    """Docker 기반 공격 실행 엔진.

    기존 docker-compose.yml로 구축된 attacker/victim 컨테이너에
    docker exec로 명령을 실행한다.
    """

    def __init__(self) -> None:
        try:
            self._client = docker.from_env(timeout=_DOCKER_CLIENT_TIMEOUT)
            self._client.ping()
        except docker.errors.DockerException as e:
            raise DockerError(f"Docker 데몬에 연결할 수 없음: {e}") from e

    def is_environment_running(self) -> bool:
        """attacker/victim 컨테이너가 실행 중인지 확인."""
        try:
            for name in (ATTACKER_CONTAINER, VICTIM_CONTAINER):
                container = self._client.containers.get(name)
                if container.status != "running":
                    return False
            return True
        except docker.errors.NotFound:
            return False

    def validate_runtime_readiness(self) -> None:
        """Docker 실행에 필요한 런타임 준비 상태를 점검한다."""
        self._compose_base_cmd()
        try:
            self._client.ping()
        except docker.errors.DockerException as e:
            raise DockerError(f"Docker 데몬에 연결할 수 없음: {e}") from e

    def start_environment(
        self,
        profile: str = EnvironmentProfile.DOCKER_VULNERABLE.value,
    ) -> None:
        """docker-compose up -d로 환경을 시작."""
        logger.info(
            "docker_environment_starting",
            compose_dir=COMPOSE_DIR,
            profile=profile,
        )
        result = self._run_compose(
            ["up", "-d"],
            timeout=120,
            extra_env={"ATTACK_SIM_ENV_PROFILE": profile},
        )
        if result.returncode != 0:
            raise DockerError(f"docker compose up 실패: {result.stderr}")

        # 첫 기동/이미지 pull이 느린 서버를 고려해 running 상태를 충분히 기다린다.
        deadline = time.monotonic() + _CONTAINER_START_TIMEOUT
        while time.monotonic() < deadline:
            if self.is_environment_running():
                self._wait_for_service_readiness()
                logger.info("docker_environment_started")
                return
            time.sleep(1)

        statuses = self._container_statuses()
        raise DockerError(f"컨테이너 시작 타임아웃: {statuses}")

    def stop_environment(self) -> None:
        """docker-compose down -v로 환경을 정리."""
        logger.info("docker_environment_stopping", compose_dir=COMPOSE_DIR)
        result = self._run_compose(["down", "-v"], timeout=60)
        if result.returncode != 0:
            logger.warning("docker_compose_down_failed", stderr=result.stderr)
        logger.info("docker_environment_stopped")

    @staticmethod
    def _compose_base_cmd() -> list[str]:
        """Return available Docker Compose command."""
        if shutil.which("docker-compose") is not None:
            return ["docker-compose"]
        if shutil.which("docker") is not None:
            return ["docker", "compose"]
        raise DockerError("docker compose 바이너리를 찾을 수 없음")

    def _run_compose(
        self,
        args: list[str],
        *,
        timeout: int,
        extra_env: dict[str, str] | None = None,
    ) -> Any:
        """Run docker compose command with shared cwd/settings."""
        import subprocess

        env = dict(os.environ)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [*self._compose_base_cmd(), *args],
            cwd=COMPOSE_DIR,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )

    def execute_step(self, step: TestStep, timeout: int = 60) -> StepResult:
        """개별 공격 단계를 실행한다.

        Args:
            step: 실행할 공격 단계.
            timeout: 명령 실행 타임아웃(초).

        Returns:
            StepResult: 실행 결과.
        """
        # Docker client 타임아웃보다 짧게 제한하여 API 연결 끊김 방지
        timeout = max(1, min(timeout, _DOCKER_CLIENT_TIMEOUT - 10))
        container_name = self._resolve_container(step.target)

        logger.info(
            "step_executing",
            technique=step.technique,
            command=step.command,
            container=container_name,
        )

        start = time.time()
        try:
            container = self._client.containers.get(container_name)
            exec_result = self._exec_with_timeout(container, step.command, timeout)

            duration = time.time() - start

            if exec_result is None:
                # 호스트 측 타임아웃 — 컨테이너 내 timeout 명령도 실패한 경우
                logger.warning(
                    "step_host_timeout",
                    technique=step.technique,
                    timeout=timeout,
                )
                return StepResult(
                    technique=step.technique,
                    command=step.command,
                    execution_mode=ExecutionMode.DOCKER,
                    status=ExecutionStatus.TIMEOUT,
                    error="호스트 측 타임아웃 (컨테이너 응답 없음)",
                    duration_seconds=round(duration, 2),
                )

            raw_output = exec_result.output or (None, None)
            stdout_raw = raw_output[0][:_MAX_OUTPUT_BYTES] if raw_output[0] else b""
            stderr_raw = raw_output[1][:_MAX_OUTPUT_BYTES] if raw_output[1] else b""
            stdout = stdout_raw.decode("utf-8", errors="replace")
            stderr = stderr_raw.decode("utf-8", errors="replace")

            if exec_result.exit_code == 0:
                status = ExecutionStatus.SUCCESS
            elif exec_result.exit_code == 124:
                status = ExecutionStatus.TIMEOUT
            else:
                status = ExecutionStatus.FAILED

            logger.info(
                "step_completed",
                technique=step.technique,
                status=status.value,
                exit_code=exec_result.exit_code,
                duration=round(duration, 2),
            )

            return StepResult(
                technique=step.technique,
                command=step.command,
                execution_mode=ExecutionMode.DOCKER,
                status=status,
                output=stdout.strip(),
                error=stderr.strip(),
                duration_seconds=round(duration, 2),
            )

        except docker.errors.NotFound:
            duration = time.time() - start
            return StepResult(
                technique=step.technique,
                command=step.command,
                execution_mode=ExecutionMode.DOCKER,
                status=ExecutionStatus.FAILED,
                error=f"컨테이너를 찾을 수 없음: {container_name}",
                duration_seconds=round(duration, 2),
            )
        except Exception as e:
            duration = time.time() - start
            return StepResult(
                technique=step.technique,
                command=step.command,
                execution_mode=ExecutionMode.DOCKER,
                status=ExecutionStatus.FAILED,
                error=str(e),
                duration_seconds=round(duration, 2),
            )

    @staticmethod
    def _exec_with_timeout(container, command: str, timeout: int) -> Any:
        """호스트 측 타임아웃으로 exec_run을 실행한다.

        컨테이너 내부의 timeout 명령이 실패하더라도 호스트에서 데드라인을 보장한다.
        타임아웃 시 None을 반환한다.
        """
        result_holder: list[Any] = [None, None]  # [exec_result, exception]

        def run():
            try:
                result_holder[0] = container.exec_run(
                    cmd=["timeout", str(timeout), "bash", "-c", command],
                    demux=True,
                )
            except Exception as e:
                result_holder[1] = e

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        thread.join(timeout=timeout + _HOST_TIMEOUT_GRACE)

        if thread.is_alive():
            return None
        if result_holder[1] is not None:
            raise result_holder[1]
        return result_holder[0]

    def _resolve_container(self, target: str) -> str:
        """target 이름을 컨테이너 이름으로 변환.

        Raises:
            ValueError: 알 수 없는 target 이름인 경우.
        """
        mapping = {
            "attacker": ATTACKER_CONTAINER,
            "victim": VICTIM_CONTAINER,
        }
        result = mapping.get(target)
        if result is None:
            raise ValueError(f"알 수 없는 target: '{target}'. 허용 값: {list(mapping.keys())}")
        return result

    def _container_statuses(self) -> dict[str, str]:
        """attacker/victim 컨테이너 상태를 요약한다."""
        statuses: dict[str, str] = {}
        for name in (ATTACKER_CONTAINER, VICTIM_CONTAINER):
            try:
                statuses[name] = str(self._client.containers.get(name).status)
            except docker.errors.NotFound:
                statuses[name] = "missing"
            except Exception as exc:  # pragma: no cover - diagnostic fallback
                statuses[name] = f"error:{exc}"
        return statuses

    def _wait_for_service_readiness(self) -> None:
        """Wait until victim HTTP CGI and SSH are usable from attacker."""
        deadline = time.monotonic() + _SERVICE_READY_TIMEOUT
        while time.monotonic() < deadline:
            if self._probe_http_cgi_ready() and self._probe_ssh_ready():
                return
            time.sleep(_SERVICE_READY_POLL_INTERVAL)
        raise DockerError("컨테이너는 실행 중이지만 victim HTTP/SSH readiness 대기 타임아웃")

    def _probe_http_cgi_ready(self) -> bool:
        return self._probe_from_attacker(
            "curl -fsS 'http://10.10.0.3/cgi-bin/cmd.sh?cmd=echo+ready' | grep -q '^ready$'"
        )

    def _probe_ssh_ready(self) -> bool:
        return self._probe_from_attacker(
            "sshpass -p 'password123' ssh -o StrictHostKeyChecking=no -o ConnectTimeout=3 victim@10.10.0.3 'echo ready' | grep -q '^ready$'"
        )

    def _probe_from_attacker(self, command: str) -> bool:
        try:
            container = self._client.containers.get(ATTACKER_CONTAINER)
            result = cast(
                Any,
                container.exec_run(
                    cmd=["timeout", "5", "bash", "-lc", command],
                    demux=True,
                ),
            )
            return bool(getattr(result, "exit_code", 1) == 0)
        except Exception:
            return False
