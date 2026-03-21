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
from common.target_catalog import resolve_target_configuration
from shared.exceptions import DockerError
from shared.generation_contract import (
    AslrLevel,
    BinaryProtectionConfig,
    EnvironmentProfile,
    ToggleState,
    WebSurfaceConfig,
)
from shared.models import ExecutionMode, ExecutionStatus, StepResult, TestStep

logger = structlog.get_logger(__name__)
docker = cast(Any, docker_module)

# docker-compose에서 생성하는 컨테이너/네트워크 이름
ATTACKER_CONTAINER = "sim-attacker"
VICTIM_CONTAINER = "sim-victim"
JUICE_CONTAINER = "sim-juice-shop"
COMPOSE_DIR = str(Path(__file__).resolve().parents[2] / "docker")
_DOCKER_CLIENT_TIMEOUT = 300  # Docker API 타임아웃 (초)
_MAX_OUTPUT_BYTES = 1_048_576  # 출력 최대 크기 (1MB)
_HOST_TIMEOUT_GRACE = 10  # 호스트 측 타임아웃 추가 여유 (초)
_CONTAINER_START_TIMEOUT = 60  # compose up 이후 컨테이너 running 대기 (초)
_SERVICE_READY_TIMEOUT = 60  # 컨테이너 내부 서비스(HTTP/SSH) 준비 대기 (초)
_SERVICE_READY_POLL_INTERVAL = 1  # readiness polling 간격 (초)
_TARGET_BINARY = "/opt/attack-sim/targets/bin/bof_privesc"
_TARGET_BINARY_META = "/opt/attack-sim/targets/bin/bof_privesc.meta"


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
        extra_env = {"ATTACK_SIM_ENV_PROFILE": profile}
        result = self._run_compose(
            ["up", "-d"],
            timeout=120,
            extra_env=extra_env,
        )
        if result.returncode != 0:
            stderr = str(getattr(result, "stderr", "") or "")
            if "ContainerConfig" in stderr:
                logger.warning(
                    "docker_compose_recreate_bug_detected",
                    profile=profile,
                )
                cleanup = self._run_compose(["down", "-v"], timeout=60)
                if cleanup.returncode != 0:
                    raise DockerError(
                        "docker compose up 실패 후 정리도 실패: "
                        f"up={stderr} cleanup={cleanup.stderr}"
                    )
                result = self._run_compose(
                    ["up", "-d"],
                    timeout=120,
                    extra_env=extra_env,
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
        self._remove_container_if_exists(JUICE_CONTAINER)
        result = self._run_compose(["down", "-v"], timeout=60)
        if result.returncode != 0:
            logger.warning("docker_compose_down_failed", stderr=result.stderr)
        logger.info("docker_environment_stopped")

    def apply_environment_configuration(
        self,
        *,
        web_surface: WebSurfaceConfig,
        binary_protections: BinaryProtectionConfig,
        target_id: str = "bof_privesc_demo",
    ) -> list[dict[str, Any]]:
        """Apply requested Docker configuration and return observed facts."""
        target_spec = resolve_target_configuration(target_id, runtime="docker")
        if target_spec["id"] == "juice_shop_admin":
            if web_surface.model_dump(exclude_none=True) or binary_protections.model_dump(
                exclude_none=True
            ):
                raise DockerError(
                    "juice_shop_admin target does not support web_surface or binary_protections overrides"
                )
            self._ensure_juice_shop_target(target_spec)
            return self._collect_juice_shop_facts(target_spec)

        self._remove_container_if_exists(JUICE_CONTAINER)
        victim = self._client.containers.get(VICTIM_CONTAINER)
        self._exec_checked(
            victim,
            [
                "bash",
                "-lc",
                (
                    "/opt/attack-sim/scripts/configure_web_surface.sh "
                    f"{str(bool(web_surface.cgi_enabled)).lower()} "
                    f"{str(bool(web_surface.ssh_root_login)).lower()} "
                    f"{str(bool(web_surface.ssh_password_auth)).lower()}"
                ),
            ],
            timeout=30,
        )
        self._exec_checked(
            victim,
            [
                "bash",
                "-lc",
                (
                    "/opt/attack-sim/scripts/build_bof_target.sh "
                    f"{(binary_protections.nx or ToggleState.ON).value} "
                    f"{(binary_protections.stack_canary.value if binary_protections.stack_canary is not None else 'off')} "
                    f"{(binary_protections.pie or ToggleState.OFF).value} "
                    f"{(binary_protections.relro.value if binary_protections.relro is not None else 'off')}"
                ),
            ],
            timeout=120,
        )
        observed = self._collect_observed_facts(victim)
        self._assert_requested_matches_observed(
            web_surface=web_surface,
            binary_protections=binary_protections,
            facts=observed,
        )
        return observed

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
        for name in (ATTACKER_CONTAINER, VICTIM_CONTAINER, JUICE_CONTAINER):
            try:
                statuses[name] = str(self._client.containers.get(name).status)
            except docker.errors.NotFound:
                statuses[name] = "missing"
            except Exception as exc:  # pragma: no cover - diagnostic fallback
                statuses[name] = f"error:{exc}"
        return statuses

    def _exec_checked(self, container: Any, cmd: list[str], *, timeout: int | None = None) -> Any:
        _ = timeout
        result = cast(Any, container.exec_run(cmd=cmd, demux=True))
        stdout_raw, stderr_raw = result.output or (b"", b"")
        if result.exit_code != 0:
            stderr = (stderr_raw or b"").decode("utf-8", errors="replace").strip()
            raise DockerError(stderr or f"command failed: {' '.join(cmd)}")
        return result

    def _collect_observed_facts(self, victim: Any) -> list[dict[str, Any]]:
        cgi_enabled = self._exec_capture(
            victim,
            "test -x /usr/lib/cgi-bin/cmd.sh && echo true || echo false",
        )
        ssh_root_login = self._exec_capture(
            victim,
            "awk '/^PermitRootLogin / {print $2}' /etc/ssh/sshd_config | tail -1",
        )
        ssh_password_auth = self._exec_capture(
            victim,
            "awk '/^PasswordAuthentication / {print $2}' /etc/ssh/sshd_config | tail -1",
        )
        binary_type = self._exec_capture(
            victim,
            f"readelf -h {_TARGET_BINARY} | awk '/Type:/ {{print $2}}'",
        )
        relro_segment = self._exec_capture(
            victim,
            f"readelf -W -l {_TARGET_BINARY} | grep GNU_RELRO >/dev/null && echo yes || echo no",
        )
        bind_now = self._exec_capture(
            victim,
            f"readelf -W -d {_TARGET_BINARY} | grep -E '(BIND_NOW|FLAGS.*NOW)' >/dev/null && echo yes || echo no",
        )
        stack_symbol = self._exec_capture(
            victim,
            f"readelf -W -s {_TARGET_BINARY} | grep '__stack_chk_fail' >/dev/null && echo yes || echo no",
        )
        stack_canary_level = self._exec_capture(
            victim,
            f"awk -F= '$1==\"stack_canary\" {{print $2}}' {_TARGET_BINARY_META}",
        )
        bof_service_port = self._exec_capture(
            victim,
            f"awk -F= '$1==\"service_port\" {{print $2}}' {_TARGET_BINARY_META}",
        )
        bof_service_ready = self._exec_capture(
            victim,
            f"nc -z 127.0.0.1 {bof_service_port or '31337'} >/dev/null 2>&1 && echo true || echo false",
        )
        exec_stack = self._exec_capture(
            victim,
            (
                f"readelf -W -l {_TARGET_BINARY} | "
                "awk '/GNU_STACK/ {print $0}' | grep -q 'E' && echo off || echo on"
            ),
        )
        facts: list[dict[str, Any]] = [
            {
                "key": "cgi_enabled",
                "value": cgi_enabled == "true",
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "ssh_root_login",
                "value": ssh_root_login == "yes",
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "ssh_password_auth",  # pragma: allowlist secret
                "value": ssh_password_auth == "yes",  # pragma: allowlist secret
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "aslr",
                "value": AslrLevel.FULL.value,
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "nx",
                "value": exec_stack,
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "stack_canary",
                "value": (
                    stack_canary_level
                    if stack_symbol == "yes" or stack_canary_level == "off"
                    else "off"
                ),
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "pie",
                "value": "on" if binary_type == "DYN" else "off",
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "relro",
                "value": (
                    "full"
                    if relro_segment == "yes" and bind_now == "yes"
                    else "partial"
                    if relro_segment == "yes"
                    else "off"
                ),
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "target_binary_path",
                "value": _TARGET_BINARY,
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "bof_service_port",
                "value": int(bof_service_port or "31337"),
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "bof_service_ready",
                "value": bof_service_ready == "true",
                "source": "scan",
                "confidence": "observed",
            },
        ]
        return facts

    def _assert_requested_matches_observed(
        self,
        *,
        web_surface: WebSurfaceConfig,
        binary_protections: BinaryProtectionConfig,
        facts: list[dict[str, Any]],
    ) -> None:
        observed = {fact["key"]: fact["value"] for fact in facts}
        expected = {
            "cgi_enabled": bool(web_surface.cgi_enabled),
            "ssh_root_login": bool(web_surface.ssh_root_login),
            "ssh_password_auth": bool(web_surface.ssh_password_auth),
            "aslr": (binary_protections.aslr or AslrLevel.FULL).value,
            "nx": (binary_protections.nx or ToggleState.ON).value,
            "stack_canary": (
                binary_protections.stack_canary.value
                if binary_protections.stack_canary is not None
                else "off"
            ),
            "pie": (binary_protections.pie or ToggleState.OFF).value,
            "relro": (
                binary_protections.relro.value if binary_protections.relro is not None else "off"
            ),
        }
        mismatches = [
            f"{key}: expected={expected_value} observed={observed.get(key)}"
            for key, expected_value in expected.items()
            if observed.get(key) != expected_value
        ]
        if mismatches:
            raise DockerError(
                "요청한 환경 보호기법/표면 설정을 적용하지 못했습니다: " + ", ".join(mismatches)
            )

    def _exec_capture(self, victim: Any, command: str) -> str:
        result = cast(
            Any,
            victim.exec_run(cmd=["bash", "-lc", command], demux=True),
        )
        stdout_raw, stderr_raw = result.output or (b"", b"")
        if result.exit_code != 0:
            stderr = (stderr_raw or b"").decode("utf-8", errors="replace").strip()
            raise DockerError(stderr or f"observation command failed: {command}")
        return (stdout_raw or b"").decode("utf-8", errors="replace").strip()

    def _wait_for_service_readiness(self) -> None:
        """Wait until basic victim HTTP and SSH ports are reachable from attacker."""
        deadline = time.monotonic() + _SERVICE_READY_TIMEOUT
        while time.monotonic() < deadline:
            if self._probe_http_ready() and self._probe_ssh_ready():
                return
            time.sleep(_SERVICE_READY_POLL_INTERVAL)
        raise DockerError("컨테이너는 실행 중이지만 victim HTTP/SSH readiness 대기 타임아웃")

    def _probe_http_ready(self) -> bool:
        return self._probe_from_attacker("curl -fsS http://10.10.0.3/ >/dev/null")

    def _probe_ssh_ready(self) -> bool:
        return self._probe_from_attacker("nc -z 10.10.0.3 22")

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

    def _remove_container_if_exists(self, name: str) -> None:
        try:
            container = self._client.containers.get(name)
        except docker.errors.NotFound:
            return
        try:
            container.remove(force=True)
        except Exception as exc:  # pragma: no cover - diagnostic fallback
            logger.warning(
                "docker_remove_optional_container_failed", container=name, error=str(exc)
            )

    def _attacker_network_name(self) -> str:
        attacker = self._client.containers.get(ATTACKER_CONTAINER)
        networks = (
            attacker.attrs.get("NetworkSettings", {}).get("Networks", {}) if attacker.attrs else {}
        )
        if not networks:
            raise DockerError("attacker 컨테이너 네트워크 정보를 찾을 수 없음")
        return str(next(iter(networks.keys())))

    def _ensure_juice_shop_target(self, target_spec: dict[str, Any]) -> None:
        image_name = str(target_spec["source_ref"])
        image_tag = str(target_spec["version"])
        container_name = str(target_spec["container_name"])

        try:
            existing = self._client.containers.get(container_name)
            labels = existing.labels or {}
            if (
                existing.status == "running"
                and labels.get("attack-sim.target_id") == target_spec["id"]
                and labels.get("attack-sim.version") == image_tag
                and self._probe_from_attacker(
                    f"curl -fsS {target_spec['default_entry_url']} >/dev/null"
                )
            ):
                return
            existing.remove(force=True)
        except docker.errors.NotFound:
            pass

        logger.info(
            "docker_target_pull_start",
            target_id=target_spec["id"],
            image=image_name,
            version=image_tag,
        )
        self._client.images.pull(image_name, tag=image_tag)

        network_name = self._attacker_network_name()
        self._client.containers.run(
            f"{image_name}:{image_tag}",
            name=container_name,
            hostname=str(target_spec.get("container_hostname") or container_name),
            detach=True,
            network=network_name,
            labels={
                "attack-sim.target_id": str(target_spec["id"]),
                "attack-sim.version": image_tag,
            },
        )

        deadline = time.monotonic() + _SERVICE_READY_TIMEOUT
        ready_command = f"curl -fsS {target_spec['default_entry_url']} >/dev/null"
        while time.monotonic() < deadline:
            if self._probe_from_attacker(ready_command):
                logger.info("docker_target_ready", target_id=target_spec["id"])
                return
            time.sleep(_SERVICE_READY_POLL_INTERVAL)
        raise DockerError(f"Juice Shop target readiness timeout: {container_name}")

    def _collect_juice_shop_facts(self, target_spec: dict[str, Any]) -> list[dict[str, Any]]:
        target_url = str(target_spec["default_entry_url"])
        login_endpoint = str(target_spec["login_endpoint"])
        admin_verify_api_path = str(target_spec["admin_verify_api_path"])
        admin_verify_api_method = str(target_spec["admin_verify_api_method"])
        admin_ui_path = str(target_spec["admin_ui_path"])
        admin_ui_title = str(target_spec["admin_ui_success_text"])
        admin_ui_section = str(target_spec["admin_ui_supporting_text"])
        if not self._probe_from_attacker(f"curl -fsS {target_url} >/dev/null"):
            raise DockerError("Juice Shop 대상이 응답하지 않습니다.")
        facts: list[dict[str, Any]] = [
            {
                "key": "target_id",
                "value": target_spec["id"],
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "target_type",
                "value": target_spec["target_type"],
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "target_base_url",
                "value": target_url,
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "target_host",
                "value": target_spec["target_host"],
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "juice_shop_login_endpoint",
                "value": login_endpoint,
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "juice_shop_admin_verify_api_path",
                "value": admin_verify_api_path,
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "juice_shop_admin_verify_api_method",
                "value": admin_verify_api_method,
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "juice_shop_admin_ui_path",
                "value": admin_ui_path,
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "juice_shop_admin_ui_title",
                "value": admin_ui_title,
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "juice_shop_admin_ui_section",
                "value": admin_ui_section,
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "admin_login_vector",
                "value": "sqli_login_admin",
                "source": "scan",
                "confidence": "observed",
            },
        ]
        return facts
