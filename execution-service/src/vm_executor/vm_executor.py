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
from typing import Optional

import paramiko
import structlog

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from shared.exceptions import VMBootTimeout, VMError
from shared.models import ExecutionMode, ExecutionStatus, StepResult, TestStep

from vm_executor.vm_pool import VMPool

logger = structlog.get_logger(__name__)

# SSH 연결 설정
_SSH_PORT = 2222
_SSH_CONNECT_TIMEOUT = 10  # SSH 연결 시도 타임아웃 (초)
_SSH_BOOT_WAIT_MAX = 60  # VM 부팅 + SSH 대기 최대 시간 (초)
_SSH_BOOT_POLL_INTERVAL = 2  # SSH 연결 시도 간격 (초)

# QEMU 설정
_QEMU_MEMORY_MB = 512
_QEMU_CPUS = 2
_QEMU_SHUTDOWN_TIMEOUT = 10  # QEMU 프로세스 종료 대기 (초)
_MAX_OUTPUT_BYTES = 1_048_576  # 출력 최대 크기 (1MB)
_HOST_TIMEOUT_GRACE = 10  # 호스트 측 타임아웃 추가 여유 (초)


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
        self._ssh_port = ssh_port
        self._qemu_process: Optional[subprocess.Popen] = None
        self._overlay_path: Optional[Path] = None
        self._exec_id: Optional[str] = None

    @property
    def is_available(self) -> bool:
        """QEMU/KVM을 사용할 수 있는 환경인지 확인."""
        return self._vm_pool.is_qemu_available()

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

        # 2. QEMU 프로세스 시작
        try:
            self._qemu_process = self._start_qemu(self._overlay_path)
        except Exception as e:
            self._cleanup_overlay()
            raise VMError(f"QEMU 프로세스 시작 실패: {e}") from e

        # 3. SSH 대기
        try:
            self._wait_for_ssh()
        except VMBootTimeout:
            self.stop_environment()
            raise

        logger.info("vm_environment_started", exec_id=exec_id)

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

    def _start_qemu(self, overlay_path: Path) -> subprocess.Popen:
        """QEMU 프로세스를 시작한다.

        Args:
            overlay_path: overlay qcow2 파일 경로.

        Returns:
            QEMU 프로세스.
        """
        cmd = [
            "qemu-system-x86_64",
            "-machine", "q35,accel=kvm:tcg",
            "-m", str(_QEMU_MEMORY_MB),
            "-smp", str(_QEMU_CPUS),
            "-nographic",
            "-drive", f"file={overlay_path},format=qcow2",
            "-netdev", f"user,id=net0,hostfwd=tcp::{self._ssh_port}-:22",
            "-device", "virtio-net-pci,netdev=net0",
        ]

        logger.info("qemu_starting", cmd=" ".join(cmd))

        process = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            preexec_fn=os.setsid,
        )

        # 즉시 종료 확인 (바이너리 없음, 권한 부족 등)
        time.sleep(0.5)
        if process.poll() is not None:
            stderr = process.stderr.read().decode("utf-8", errors="replace") if process.stderr else ""
            raise VMError(f"QEMU 즉시 종료 (exit={process.returncode}): {stderr[:500]}")

        return process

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

        raise VMBootTimeout(
            f"VM SSH 연결 대기 시간 초과 ({_SSH_BOOT_WAIT_MAX}초): {last_error}"
        )

    def _create_ssh_client(self, timeout: int = _SSH_CONNECT_TIMEOUT) -> paramiko.SSHClient:
        """SSH 클라이언트를 생성하고 연결한다.

        Args:
            timeout: 연결 타임아웃(초).

        Returns:
            연결된 SSHClient.
        """
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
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

    def _exec_with_timeout(
        self,
        command: str,
        timeout: int,
    ) -> Optional[tuple[int, str, str]]:
        """호스트 측 타임아웃으로 SSH 명령을 실행한다.

        DockerExecutor의 _exec_with_timeout 패턴을 따른다.
        타임아웃 시 None을 반환한다.

        Args:
            command: 실행할 명령어.
            timeout: 타임아웃(초).

        Returns:
            (exit_code, stdout, stderr) 또는 None (타임아웃).
        """
        result_holder: list = [None, None]  # [result_tuple, exception]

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
                    exit_code = stdout_ch.recv_exit_status()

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
        return result_holder[0]


def _shell_quote(s: str) -> str:
    """쉘 안전한 single-quote 래핑.

    bash -c 'command' 형태로 전달하기 위해 내부의 single quote를 이스케이프한다.
    """
    return "'" + s.replace("'", "'\"'\"'") + "'"
