"""VM Executor — QEMU/KVM 기반 VM에서 공격을 실행하는 엔진.

subprocess로 QEMU 프로세스를 관리하고, paramiko SSH로 명령을 실행한다.
DockerExecutor와 동일한 execute_step(step, timeout) -> StepResult 시그니처를 사용한다.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, cast

import paramiko  # type: ignore[import-untyped]
import structlog

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from shared.exceptions import VMBootTimeout, VMError
from shared.generation_contract import (
    AslrLevel,
    BinaryProtectionConfig,
    RelroLevel,
    StackCanaryLevel,
    ToggleState,
    WebSurfaceConfig,
)
from shared.models import ExecutionMode, ExecutionStatus, StepResult, TestStep
from vm_executor.vm_pool import VMPool

logger = structlog.get_logger(__name__)

# SSH 연결 설정
_SSH_PORT = 2222
_SSH_PORT_RETRY_WINDOW = 32  # 포트 충돌 시 재시도 범위
_SSH_CONNECT_TIMEOUT = 10  # SSH 연결 시도 타임아웃 (초)
_SSH_BOOT_WAIT_MAX = 60  # VM 부팅 + SSH 대기 최대 시간 (초)
_SSH_BOOT_POLL_INTERVAL = 2  # SSH 연결 시도 간격 (초)

# QEMU 설정
_QEMU_MEMORY_MB = 512
_QEMU_CPUS = 2
_QEMU_SHUTDOWN_TIMEOUT = 10  # QEMU 프로세스 종료 대기 (초)
_MAX_OUTPUT_BYTES = 1_048_576  # 출력 최대 크기 (1MB)
_HOST_TIMEOUT_GRACE = 10  # 호스트 측 타임아웃 추가 여유 (초)
_KVM_SMOKE_TIMEOUT = 2  # KVM 가속 스모크 테스트 제한 시간 (초)
_SSH_CONNECT_RETRIES = 3  # 부팅 직후 SSH banner/read timeout 완화용 재시도 횟수
_SSH_CONNECT_RETRY_DELAY = 1.0  # SSH 재시도 간격(초)
_REMOTE_ATTACK_SIM_ROOT = "/opt/attack-sim"
_REMOTE_TARGET_BINARY = f"{_REMOTE_ATTACK_SIM_ROOT}/targets/bin/bof_privesc"
_REMOTE_TARGET_BINARY_META = f"{_REMOTE_ATTACK_SIM_ROOT}/targets/bin/bof_privesc.meta"
_REMOTE_TARGET_SOURCE = f"{_REMOTE_ATTACK_SIM_ROOT}/targets/src/bof_privesc.c"
_REMOTE_BUILD_SCRIPT = f"{_REMOTE_ATTACK_SIM_ROOT}/scripts/build_bof_target.sh"
_REMOTE_EXPLOIT_SCRIPT = f"{_REMOTE_ATTACK_SIM_ROOT}/scripts/exploit_bof_target.py"
_REMOTE_SERVICE_SCRIPT = f"{_REMOTE_ATTACK_SIM_ROOT}/scripts/bof_privesc_service.py"
_REMOTE_SERVICE_LAUNCHER = f"{_REMOTE_ATTACK_SIM_ROOT}/scripts/launch_bof_service.py"
_REMOTE_SERVICE_LOG = "/tmp/attack-sim-bof-service.log"
_REMOTE_SERVICE_PID = "/tmp/attack-sim-bof-service.pid"
_LOCAL_ATTACK_SIM_ASSETS = Path(__file__).resolve().parents[2] / "docker" / "victim"
_LOCAL_TARGET_SOURCE = _LOCAL_ATTACK_SIM_ASSETS / "targets" / "src" / "bof_privesc.c"
_LOCAL_BUILD_SCRIPT = _LOCAL_ATTACK_SIM_ASSETS / "scripts" / "build_bof_target.sh"
_LOCAL_EXPLOIT_SCRIPT = _LOCAL_ATTACK_SIM_ASSETS / "scripts" / "exploit_bof_target.py"
_LOCAL_SERVICE_SCRIPT = _LOCAL_ATTACK_SIM_ASSETS / "scripts" / "bof_privesc_service.py"
_LOCAL_SERVICE_LAUNCHER = _LOCAL_ATTACK_SIM_ASSETS / "scripts" / "launch_bof_service.py"
_VM_BOF_SERVICE_PORT = 31337
_DEFAULT_QEMU_ACCEL = "kvm:tcg"
_SUPPORTED_QEMU_ACCEL = {"kvm:tcg", "kvm", "tcg"}


class VMExecutor:
    """QEMU/KVM 기반 공격 실행 엔진.

    qcow2 overlay 기반으로 매 실행마다 깨끗한 VM 상태를 보장한다.
    Golden Image에서 overlay를 생성하여 사용하고, 종료 시 삭제한다.
    """

    def __init__(
        self,
        vm_pool: VMPool | None = None,
        ssh_user: str = "victim",
        ssh_password: str = "password123",
        ssh_port: int = _SSH_PORT,
    ) -> None:
        self._vm_pool = vm_pool or VMPool()
        self._ssh_user = ssh_user
        self._ssh_password = ssh_password
        self._base_ssh_port = max(1, min(65535, ssh_port))
        self._ssh_port = self._base_ssh_port
        self._qemu_process: subprocess.Popen | None = None
        self._overlay_path: Path | None = None
        self._exec_id: str | None = None

    @property
    def is_available(self) -> bool:
        """QEMU/KVM을 사용할 수 있는 환경인지 확인."""
        return bool(self._vm_pool.is_qemu_available())

    def collect_readiness_issues(self) -> list[str]:
        """VM 실행 사전 점검 결과를 문자열 목록으로 반환한다."""
        issues: list[str] = []

        if not self._vm_pool.is_qemu_available():
            issues.append("qemu-system-x86_64 바이너리를 찾을 수 없음")

        if not self._vm_pool.is_golden_image_ready():
            issues.append(f"Golden Image가 없음: {self._vm_pool.golden_image}")

        kvm_path = Path("/dev/kvm")
        if not kvm_path.exists():
            issues.append("/dev/kvm 장치를 찾을 수 없음")
        elif not os.access(kvm_path, os.R_OK | os.W_OK):
            issues.append("/dev/kvm 읽기/쓰기 권한 없음")

        if not issues:
            smoke_issue = self._run_kvm_smoke_test()
            if smoke_issue:
                issues.append(smoke_issue)

        return issues

    @staticmethod
    def _run_kvm_smoke_test() -> str | None:
        """KVM 가속이 실제로 동작하는지 qemu 단기 실행으로 확인한다."""
        cmd = [
            "qemu-system-x86_64",
            "-machine",
            "accel=kvm",
            "-display",
            "none",
            "-nographic",
            "-nodefaults",
            "-S",
            "-monitor",
            "none",
            "-serial",
            "none",
        ]
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=_KVM_SMOKE_TIMEOUT,
                check=False,
            )
            stderr = (result.stderr or "").strip()
            if stderr:
                first_line = stderr.splitlines()[0]
                return f"KVM 스모크 테스트 실패: {first_line}"
            return "KVM 스모크 테스트가 즉시 종료됨 (가속 미동작 가능)"
        except subprocess.TimeoutExpired:
            return None
        except FileNotFoundError:
            return "qemu-system-x86_64 바이너리를 찾을 수 없음"
        except Exception as e:
            return f"KVM 스모크 테스트 실패: {e}"

    def start_environment(self, exec_id: str = "default") -> None:
        """VM 환경을 시작한다.

        1. overlay qcow2 생성 (Golden Image 기반)
        2. QEMU 프로세스 시작 (-daemonize 미사용, Popen으로 관리)
        3. SSH 연결 대기

        Args:
            exec_id: 실행 ID (overlay 파일명에 사용).

        Raises:
            VMError: Golden Image가 없거나 QEMU 시작 실패.
            VMBootTimeout: SSH 연결 대기 시간 초과.
        """
        self._exec_id = exec_id
        logger.info("vm_environment_starting", exec_id=exec_id)

        # 1. overlay 생성
        self._overlay_path = self._vm_pool.create_overlay(exec_id)
        logger.info("vm_overlay_created", path=str(self._overlay_path))

        # 2. QEMU 프로세스 시작 (포트 충돌 시 자동 재시도)
        start_error: Exception | None = None
        for port in self._iter_ssh_ports():
            self._ssh_port = port
            try:
                assert self._overlay_path is not None
                self._qemu_process = self._start_qemu(self._overlay_path)
                start_error = None
                break
            except Exception as e:
                start_error = e
                if self._is_port_forward_conflict(str(e)):
                    logger.warning(
                        "qemu_hostfwd_conflict_retry",
                        exec_id=exec_id,
                        ssh_port=port,
                        error=str(e),
                    )
                    continue
                self._cleanup_overlay()
                raise VMError(f"QEMU 프로세스 시작 실패: {e}") from e

        if self._qemu_process is None:
            self._cleanup_overlay()
            raise VMError(
                "QEMU 프로세스 시작 실패: SSH 포트 충돌 재시도 한도 초과 "
                f"(base={self._base_ssh_port}, tries={_SSH_PORT_RETRY_WINDOW}): {start_error}"
            )

        # 3. SSH 대기
        try:
            self._wait_for_ssh()
        except VMBootTimeout:
            self.stop_environment()
            raise

        logger.info("vm_environment_started", exec_id=exec_id)

    def _iter_ssh_ports(self) -> list[int]:
        """QEMU hostfwd에 사용할 SSH 포트 후보를 반환한다."""
        ports: list[int] = []
        for offset in range(_SSH_PORT_RETRY_WINDOW):
            candidate = self._base_ssh_port + offset
            if 1 <= candidate <= 65535:
                ports.append(candidate)
        return ports or [self._base_ssh_port]

    @staticmethod
    def _is_port_forward_conflict(error_text: str) -> bool:
        """QEMU user networking hostfwd 포트 충돌 여부를 판별한다."""
        lowered = error_text.lower()
        if "failed to initialize kvm" in lowered or "could not access kvm kernel module" in lowered:
            return False
        if "permission denied" in lowered and "host forwarding rule" in lowered:
            return False
        if "could not set up host forwarding rule" in lowered:
            return True
        if "address already in use" in lowered or "failed to find an available port" in lowered:
            return True
        return False

    def stop_environment(self) -> None:
        """VM 환경을 정리한다.

        1. QEMU 프로세스 종료
        2. overlay 파일 삭제
        """
        logger.info("vm_environment_stopping", exec_id=self._exec_id)

        self._stop_qemu()
        self._cleanup_overlay()

        self._qemu_process = None
        self._overlay_path = None
        logger.info("vm_environment_stopped", exec_id=self._exec_id)

    def is_environment_running(self) -> bool:
        """VM이 실행 중이고 SSH 접속이 가능한지 확인."""
        if self._qemu_process is None:
            return False
        if self._qemu_process.poll() is not None:
            return False

        # SSH 연결 테스트
        try:
            client = self._create_ssh_client(timeout=5)
            client.close()
            return True
        except Exception:
            return False

    def execute_step(self, step: TestStep, timeout: int = 60) -> StepResult:
        """개별 공격 단계를 VM에서 실행한다.

        Args:
            step: 실행할 공격 단계.
            timeout: 명령 실행 타임아웃(초).

        Returns:
            StepResult: 실행 결과.
        """
        timeout = max(1, min(timeout, 300))

        logger.info(
            "vm_step_executing",
            technique=step.technique,
            command=step.command,
        )

        start = time.time()

        if self._qemu_process is None or self._qemu_process.poll() is not None:
            return StepResult(
                technique=step.technique,
                command=step.command,
                execution_mode=ExecutionMode.VM,
                status=ExecutionStatus.FAILED,
                error="VM이 실행 중이 아님",
                duration_seconds=round(time.time() - start, 2),
            )

        try:
            result = self._exec_with_timeout(step.command, timeout)

            duration = time.time() - start

            if result is None:
                logger.warning(
                    "vm_step_host_timeout",
                    technique=step.technique,
                    timeout=timeout,
                )
                return StepResult(
                    technique=step.technique,
                    command=step.command,
                    execution_mode=ExecutionMode.VM,
                    status=ExecutionStatus.TIMEOUT,
                    error="호스트 측 타임아웃 (VM SSH 응답 없음)",
                    duration_seconds=round(duration, 2),
                )

            exit_code, stdout, stderr = result

            if exit_code == 0:
                status = ExecutionStatus.SUCCESS
            elif exit_code == 124:
                status = ExecutionStatus.TIMEOUT
            else:
                status = ExecutionStatus.FAILED

            logger.info(
                "vm_step_completed",
                technique=step.technique,
                status=status.value,
                exit_code=exit_code,
                duration=round(duration, 2),
            )

            return StepResult(
                technique=step.technique,
                command=step.command,
                execution_mode=ExecutionMode.VM,
                status=status,
                output=stdout.strip(),
                error=stderr.strip(),
                duration_seconds=round(duration, 2),
            )

        except paramiko.SSHException as e:
            duration = time.time() - start
            return StepResult(
                technique=step.technique,
                command=step.command,
                execution_mode=ExecutionMode.VM,
                status=ExecutionStatus.FAILED,
                error=f"SSH 연결 실패: {e}",
                duration_seconds=round(duration, 2),
            )
        except Exception as e:
            duration = time.time() - start
            return StepResult(
                technique=step.technique,
                command=step.command,
                execution_mode=ExecutionMode.VM,
                status=ExecutionStatus.FAILED,
                error=str(e),
                duration_seconds=round(duration, 2),
            )

    def apply_environment_configuration(
        self,
        *,
        web_surface: WebSurfaceConfig,
        binary_protections: BinaryProtectionConfig,
    ) -> list[dict[str, Any]]:
        """Apply requested VM configuration and return observed facts."""
        if self._qemu_process is None or self._qemu_process.poll() is not None:
            raise VMError("VM이 실행 중이 아님")

        self._install_attack_sim_assets()
        self._configure_vm_web_surface(web_surface)
        self._configure_vm_binary_protections(binary_protections)
        self._start_bof_service()
        observed = self._collect_observed_facts()
        self._assert_requested_matches_observed(
            web_surface=web_surface,
            binary_protections=binary_protections,
            facts=observed,
        )
        return observed

    def _start_qemu(self, overlay_path: Path) -> subprocess.Popen:
        """QEMU 프로세스를 시작한다.

        Args:
            overlay_path: overlay qcow2 파일 경로.

        Returns:
            QEMU 프로세스.
        """
        cmd = [
            "qemu-system-x86_64",
            "-machine",
            self._qemu_machine_arg(),
            "-m",
            str(_QEMU_MEMORY_MB),
            "-smp",
            str(_QEMU_CPUS),
            "-nographic",
            "-drive",
            f"file={overlay_path},format=qcow2",
            "-netdev",
            f"user,id=net0,restrict=on,hostfwd=tcp::{self._ssh_port}-:22",
            "-device",
            "virtio-net-pci,netdev=net0",
        ]

        logger.info("qemu_starting", cmd=" ".join(cmd))

        process = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )

        # 즉시 종료 확인 (바이너리 없음, 권한 부족 등)
        time.sleep(0.5)
        if process.poll() is not None:
            stderr = (
                process.stderr.read().decode("utf-8", errors="replace") if process.stderr else ""
            )
            raise VMError(f"QEMU 즉시 종료 (exit={process.returncode}): {stderr[:500]}")

        return process

    @staticmethod
    def _qemu_machine_arg() -> str:
        accel = (os.environ.get("ATTACK_SIM_VM_ACCEL") or _DEFAULT_QEMU_ACCEL).strip()
        if accel not in _SUPPORTED_QEMU_ACCEL:
            logger.warning("invalid_vm_accel_override", accel=accel, default=_DEFAULT_QEMU_ACCEL)
            accel = _DEFAULT_QEMU_ACCEL
        return f"q35,accel={accel}"

    def _stop_qemu(self) -> None:
        """QEMU 프로세스를 안전하게 종료한다."""
        if self._qemu_process is None:
            return

        if self._qemu_process.poll() is not None:
            self._qemu_process = None
            return

        try:
            # SIGTERM으로 graceful 종료 시도
            os.killpg(os.getpgid(self._qemu_process.pid), signal.SIGTERM)
            try:
                self._qemu_process.wait(timeout=_QEMU_SHUTDOWN_TIMEOUT)
            except subprocess.TimeoutExpired:
                # SIGKILL로 강제 종료
                logger.warning("qemu_force_kill", pid=self._qemu_process.pid)
                os.killpg(os.getpgid(self._qemu_process.pid), signal.SIGKILL)
                self._qemu_process.wait(timeout=5)
        except ProcessLookupError:
            pass  # 이미 종료됨
        except Exception as e:
            logger.warning("qemu_stop_error", error=str(e))
        finally:
            self._qemu_process = None

    def _cleanup_overlay(self) -> None:
        """overlay 파일을 삭제한다."""
        if self._overlay_path is not None:
            self._vm_pool.remove_overlay(self._overlay_path)
            self._overlay_path = None

    def _wait_for_ssh(self) -> None:
        """VM의 SSH 서비스가 준비될 때까지 대기한다.

        Raises:
            VMBootTimeout: 대기 시간 초과.
        """
        deadline = time.monotonic() + _SSH_BOOT_WAIT_MAX
        last_error = ""

        while time.monotonic() < deadline:
            # QEMU 프로세스가 죽었는지 확인
            if self._qemu_process and self._qemu_process.poll() is not None:
                raise VMError("SSH 대기 중 QEMU 프로세스 종료됨")

            try:
                client = self._create_ssh_client(timeout=_SSH_CONNECT_TIMEOUT)
                client.close()
                logger.info("vm_ssh_ready", port=self._ssh_port)
                return
            except Exception as e:
                last_error = str(e)
                time.sleep(_SSH_BOOT_POLL_INTERVAL)

        raise VMBootTimeout(f"VM SSH 연결 대기 시간 초과 ({_SSH_BOOT_WAIT_MAX}초): {last_error}")

    def _create_ssh_client(self, timeout: int = _SSH_CONNECT_TIMEOUT) -> paramiko.SSHClient:
        """SSH 클라이언트를 생성하고 연결한다.

        Args:
            timeout: 연결 타임아웃(초).

        Returns:
            연결된 SSHClient.
        """
        last_error: Exception | None = None
        for attempt in range(1, _SSH_CONNECT_RETRIES + 1):
            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            try:
                client.connect(
                    hostname="127.0.0.1",
                    port=self._ssh_port,
                    username=self._ssh_user,
                    password=self._ssh_password,
                    timeout=timeout,
                    allow_agent=False,
                    look_for_keys=False,
                )
                return client
            except (paramiko.SSHException, TimeoutError) as exc:
                client.close()
                last_error = exc
                if attempt == _SSH_CONNECT_RETRIES:
                    break
                logger.warning(
                    "vm_ssh_connect_retry",
                    attempt=attempt,
                    ssh_port=self._ssh_port,
                    error=str(exc),
                )
                time.sleep(_SSH_CONNECT_RETRY_DELAY)

        assert last_error is not None
        raise last_error

    def _exec_with_timeout(
        self,
        command: str,
        timeout: int,
    ) -> tuple[int, str, str] | None:
        """호스트 측 타임아웃으로 SSH 명령을 실행한다.

        DockerExecutor의 _exec_with_timeout 패턴을 따른다.
        타임아웃 시 None을 반환한다.

        Args:
            command: 실행할 명령어.
            timeout: 타임아웃(초).

        Returns:
            (exit_code, stdout, stderr) 또는 None (타임아웃).
        """
        result_holder: list[Any] = [None, None]  # [result_tuple, exception]

        def run():
            try:
                client = self._create_ssh_client()
                try:
                    # VM 내부에서도 timeout 명령 사용
                    wrapped_cmd = f"timeout {timeout} bash -c {_shell_quote(command)}"
                    stdin, stdout_ch, stderr_ch = client.exec_command(
                        wrapped_cmd,
                        timeout=timeout + _HOST_TIMEOUT_GRACE,
                    )

                    stdout_data = stdout_ch.read(_MAX_OUTPUT_BYTES).decode(
                        "utf-8", errors="replace"
                    )
                    stderr_data = stderr_ch.read(_MAX_OUTPUT_BYTES).decode(
                        "utf-8", errors="replace"
                    )
                    exit_code = stdout_ch.channel.recv_exit_status()

                    result_holder[0] = (exit_code, stdout_data, stderr_data)
                finally:
                    client.close()
            except Exception as e:
                result_holder[1] = e

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        thread.join(timeout=timeout + _HOST_TIMEOUT_GRACE)

        if thread.is_alive():
            return None
        if result_holder[1] is not None:
            raise result_holder[1]
        return cast(tuple[int, str, str] | None, result_holder[0])

    def _exec_checked(self, command: str, *, timeout: int = 60) -> tuple[int, str, str]:
        result = self._exec_with_timeout(command, timeout)
        if result is None:
            raise VMError(f"명령 실행 타임아웃: {command}")
        exit_code, stdout, stderr = result
        if exit_code != 0:
            raise VMError(stderr.strip() or stdout.strip() or f"command failed: {command}")
        return exit_code, stdout, stderr

    def _exec_capture(self, command: str, *, timeout: int = 60) -> str:
        _, stdout, _ = self._exec_checked(command, timeout=timeout)
        return stdout.strip()

    def _upload_asset(self, local_path: Path, remote_path: str, *, mode: str) -> None:
        client = self._create_ssh_client()
        temp_remote = f"/tmp/{local_path.name}.{int(time.time() * 1000)}"
        try:
            sftp = client.open_sftp()
            try:
                sftp.put(str(local_path), temp_remote)
                sftp.chmod(temp_remote, 0o644)
            finally:
                sftp.close()

            install_command = (
                f"sudo install -D -m {mode} {_shell_quote(temp_remote)} {_shell_quote(remote_path)} "
                f"&& rm -f {_shell_quote(temp_remote)}"
            )
            stdin, stdout_ch, stderr_ch = client.exec_command(install_command, timeout=60)
            _ = stdin
            stdout_data = stdout_ch.read(_MAX_OUTPUT_BYTES).decode("utf-8", errors="replace")
            stderr_data = stderr_ch.read(_MAX_OUTPUT_BYTES).decode("utf-8", errors="replace")
            exit_code = stdout_ch.channel.recv_exit_status()
            if exit_code != 0:
                raise VMError(
                    stderr_data.strip()
                    or stdout_data.strip()
                    or f"asset install failed: {local_path.name}"
                )
        finally:
            client.close()

    def _install_attack_sim_assets(self) -> None:
        self._exec_checked(
            (
                "sudo mkdir -p "
                f"{_shell_quote(_REMOTE_ATTACK_SIM_ROOT + '/targets/src')} "
                f"{_shell_quote(_REMOTE_ATTACK_SIM_ROOT + '/targets/bin')} "
                f"{_shell_quote(_REMOTE_ATTACK_SIM_ROOT + '/scripts')}"
            ),
            timeout=30,
        )
        self._upload_asset(_LOCAL_TARGET_SOURCE, _REMOTE_TARGET_SOURCE, mode="0644")
        self._upload_asset(_LOCAL_BUILD_SCRIPT, _REMOTE_BUILD_SCRIPT, mode="0755")
        self._upload_asset(_LOCAL_EXPLOIT_SCRIPT, _REMOTE_EXPLOIT_SCRIPT, mode="0755")
        self._upload_asset(_LOCAL_SERVICE_SCRIPT, _REMOTE_SERVICE_SCRIPT, mode="0755")
        self._upload_asset(_LOCAL_SERVICE_LAUNCHER, _REMOTE_SERVICE_LAUNCHER, mode="0755")

    def _configure_vm_web_surface(self, web_surface: WebSurfaceConfig) -> None:
        root_login = "yes" if bool(web_surface.ssh_root_login) else "no"
        password_auth = (
            "yes" if bool(web_surface.ssh_password_auth) else "no"
        )  # pragma: allowlist secret
        configure_command = f"""sudo python3 - <<'PY'
from pathlib import Path

path = Path("/etc/ssh/sshd_config")
updates = {{
    "PermitRootLogin": "{root_login}",
    "PasswordAuthentication": "{password_auth}",
}}
lines = path.read_text(encoding="utf-8").splitlines()
seen = set()
new_lines = []
for line in lines:
    stripped = line.strip()
    matched = False
    for key, value in updates.items():
        if stripped.startswith(key) or stripped.startswith("#" + key):
            new_lines.append(f"{{key}} {{value}}")
            seen.add(key)
            matched = True
            break
    if not matched:
        new_lines.append(line)
for key, value in updates.items():
    if key not in seen:
        new_lines.append(f"{{key}} {{value}}")
path.write_text("\\n".join(new_lines) + "\\n", encoding="utf-8")
PY
sudo systemctl restart ssh || sudo systemctl restart sshd"""
        self._exec_checked(configure_command, timeout=60)

    def _configure_vm_binary_protections(
        self,
        binary_protections: BinaryProtectionConfig,
    ) -> None:
        aslr = binary_protections.aslr or AslrLevel.FULL
        nx = binary_protections.nx or ToggleState.ON
        stack_canary = binary_protections.stack_canary or StackCanaryLevel.OFF
        pie = binary_protections.pie or ToggleState.OFF
        relro = binary_protections.relro or RelroLevel.OFF
        aslr_numeric = {
            AslrLevel.OFF: "0",
            AslrLevel.PARTIAL: "1",
            AslrLevel.FULL: "2",
        }[aslr]
        self._exec_checked(
            f"sudo sysctl -w kernel.randomize_va_space={aslr_numeric}",
            timeout=30,
        )
        self._exec_checked(
            (
                f"sudo {_shell_quote(_REMOTE_BUILD_SCRIPT)} {nx.value} "
                f"{stack_canary.value} {pie.value} {relro.value}"
            ),
            timeout=120,
        )

    def _start_bof_service(self) -> None:
        start_command = (
            f"sudo python3 {_shell_quote(_REMOTE_SERVICE_LAUNCHER)} "
            f"{_shell_quote(_REMOTE_SERVICE_SCRIPT)} "
            f"{_shell_quote(_REMOTE_SERVICE_LOG)} "
            f"{_shell_quote(_REMOTE_SERVICE_PID)}"
        )
        self._exec_checked(start_command, timeout=30)
        if not self._probe_bof_service_ready(timeout=15):
            service_log = self._exec_capture(
                (
                    "bash -lc "
                    + _shell_quote(
                        f"test -f {_REMOTE_SERVICE_LOG} && tail -n 50 {_REMOTE_SERVICE_LOG} || true"
                    )
                ),
                timeout=10,
            )
            raise VMError(
                "BOF service failed to become ready"
                + (f": {service_log.strip()}" if service_log.strip() else "")
            )

    def _probe_bof_service_ready(self, timeout: int = 10) -> bool:
        probe_command = f"""python3 - <<'PY'
import socket
import time

deadline = time.time() + {timeout}
ok = False
while time.time() < deadline:
    s = socket.socket()
    s.settimeout(1)
    try:
        s.connect(("127.0.0.1", {_VM_BOF_SERVICE_PORT}))
        ok = True
        break
    except Exception:
        time.sleep(1)
    finally:
        s.close()

print("true" if ok else "false")
PY"""
        return self._exec_capture(probe_command, timeout=timeout + 5) == "true"

    def _collect_observed_facts(self) -> list[dict[str, Any]]:
        ssh_root_login = self._exec_capture(
            "awk '/^PermitRootLogin / {print $2}' /etc/ssh/sshd_config | tail -1"
        )
        ssh_password_auth = self._exec_capture(
            "awk '/^PasswordAuthentication / {print $2}' /etc/ssh/sshd_config | tail -1"
        )
        aslr_raw = self._exec_capture("cat /proc/sys/kernel/randomize_va_space")
        binary_type = self._exec_capture(
            f"readelf -h {_REMOTE_TARGET_BINARY} | awk '/Type:/ {{print $2}}'"
        )
        relro_segment = self._exec_capture(
            f"readelf -W -l {_REMOTE_TARGET_BINARY} | grep GNU_RELRO >/dev/null && echo yes || echo no"
        )
        bind_now = self._exec_capture(
            f"readelf -W -d {_REMOTE_TARGET_BINARY} | grep -E '(BIND_NOW|FLAGS.*NOW)' >/dev/null && echo yes || echo no"
        )
        stack_symbol = self._exec_capture(
            f"readelf -W -s {_REMOTE_TARGET_BINARY} | grep '__stack_chk_fail' >/dev/null && echo yes || echo no"
        )
        stack_canary_level = self._exec_capture(
            f"awk -F= '$1==\"stack_canary\" {{print $2}}' {_REMOTE_TARGET_BINARY_META}"
        )
        bof_service_port = self._exec_capture(
            f"awk -F= '$1==\"service_port\" {{print $2}}' {_REMOTE_TARGET_BINARY_META}"
        )
        bof_service_ready = "true" if self._probe_bof_service_ready(timeout=3) else "false"
        exec_stack = self._exec_capture(
            f"readelf -W -l {_REMOTE_TARGET_BINARY} | "
            "awk '/GNU_STACK/ {print $0}' | grep -q 'E' && echo off || echo on"
        )
        aslr_value = {
            "0": AslrLevel.OFF.value,
            "1": AslrLevel.PARTIAL.value,
            "2": AslrLevel.FULL.value,
        }.get(aslr_raw, AslrLevel.FULL.value)
        return [
            {
                "key": "cgi_enabled",
                "value": False,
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
                "value": aslr_value,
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
                "value": _REMOTE_TARGET_BINARY,
                "source": "scan",
                "confidence": "observed",
            },
            {
                "key": "bof_service_port",
                "value": int(bof_service_port or str(_VM_BOF_SERVICE_PORT)),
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
            raise VMError(
                "요청한 VM 환경 보호기법/표면 설정을 적용하지 못했습니다: " + ", ".join(mismatches)
            )


def _shell_quote(s: str) -> str:
    """쉘 안전한 single-quote 래핑.

    bash -c 'command' 형태로 전달하기 위해 내부의 single quote를 이스케이프한다.
    """
    return "'" + s.replace("'", "'\"'\"'") + "'"
