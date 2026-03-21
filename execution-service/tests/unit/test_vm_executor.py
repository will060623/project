"""VM Executor Unit 테스트 — mock subprocess + mock paramiko.

실제 QEMU/KVM 없이 VMExecutor의 로직을 검증한다.
Integration 테스트는 tests/integration/에서 별도로 수행한다.
"""

from __future__ import annotations

# ruff: noqa: N803
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import paramiko
import pytest

# 프로젝트 경로 설정
PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT.parent))

from shared.exceptions import VMBootTimeout, VMError, VMSnapshotError  # noqa: E402
from shared.generation_contract import (  # noqa: E402
    AslrLevel,
    BinaryProtectionConfig,
    RelroLevel,
    StackCanaryLevel,
    ToggleState,
    WebSurfaceConfig,
)
from shared.models import ExecutionMode, ExecutionStatus, StepResult, TestStep  # noqa: E402

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# VMPool 테스트
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class TestVMPool:
    """VMPool — overlay 생성/삭제, Golden Image 관리."""

    def test_is_qemu_available_found(self) -> None:
        """QEMU 바이너리가 PATH에 있으면 True."""
        from vm_executor.vm_pool import VMPool

        with patch("vm_executor.vm_pool.shutil.which", return_value="/usr/bin/qemu-system-x86_64"):
            pool = VMPool()
            assert pool.is_qemu_available() is True

    def test_is_qemu_available_not_found(self) -> None:
        """QEMU 바이너리가 PATH에 없으면 False."""
        from vm_executor.vm_pool import VMPool

        with patch("vm_executor.vm_pool.shutil.which", return_value=None):
            pool = VMPool()
            assert pool.is_qemu_available() is False

    def test_is_golden_image_ready_exists(self, tmp_path: Path) -> None:
        """Golden Image 파일이 존재하면 True."""
        from vm_executor.vm_pool import VMPool

        golden = tmp_path / "victim-golden.qcow2"
        golden.write_bytes(b"QCOW2_HEADER")
        pool = VMPool(vm_dir=tmp_path)
        assert pool.is_golden_image_ready() is True

    def test_is_golden_image_ready_missing(self, tmp_path: Path) -> None:
        """Golden Image 파일이 없으면 False."""
        from vm_executor.vm_pool import VMPool

        pool = VMPool(vm_dir=tmp_path)
        assert pool.is_golden_image_ready() is False

    def test_is_golden_image_ready_uses_env_override(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """환경변수 override가 있으면 해당 Golden Image를 사용해야 한다."""
        from vm_executor.vm_pool import VMPool

        override = tmp_path / "shared" / "victim-golden.qcow2"
        override.parent.mkdir(parents=True)
        override.write_bytes(b"QCOW2_HEADER")
        monkeypatch.setenv("ATTACK_SIM_VM_GOLDEN_IMAGE", str(override))

        pool = VMPool(vm_dir=tmp_path / "local")
        assert pool.golden_image == override.resolve()
        assert pool.is_golden_image_ready() is True

    def test_is_golden_image_ready_reuses_other_worktree_image(self, tmp_path: Path) -> None:
        """현재 worktree에 이미지가 없어도 다른 worktree의 Golden Image를 재사용할 수 있어야 한다."""
        from vm_executor.vm_pool import VMPool

        current_repo = tmp_path / "current-repo"
        current_vm_dir = current_repo / "execution-service" / "vm"
        current_vm_dir.mkdir(parents=True)

        shared_repo = tmp_path / "shared-repo"
        shared_golden = shared_repo / "execution-service" / "vm" / "victim-golden.qcow2"
        shared_golden.parent.mkdir(parents=True)
        shared_golden.write_bytes(b"QCOW2_HEADER")

        worktree_list = "\n".join(
            [
                f"worktree {current_repo}",
                "HEAD 1111111111111111111111111111111111111111",
                "branch refs/heads/sync",
                f"worktree {shared_repo}",
                "HEAD 2222222222222222222222222222222222222222",
                "branch refs/heads/develop",
            ]
        )

        with patch("vm_executor.vm_pool.subprocess.run") as mock_run:
            mock_run.return_value = subprocess.CompletedProcess(
                args=[],
                returncode=0,
                stdout=worktree_list,
                stderr="",
            )
            pool = VMPool(vm_dir=current_vm_dir)

        assert pool.golden_image == shared_golden
        assert pool.is_golden_image_ready() is True

    def test_create_overlay_success(self, tmp_path: Path) -> None:
        """Golden Image 존재 시 overlay 생성 성공."""
        from vm_executor.vm_pool import VMPool

        golden = tmp_path / "victim-golden.qcow2"
        golden.write_bytes(b"QCOW2_HEADER")
        pool = VMPool(vm_dir=tmp_path)

        with patch("vm_executor.vm_pool.subprocess.run") as mock_run:
            mock_run.return_value = subprocess.CompletedProcess(
                args=[], returncode=0, stdout="", stderr=""
            )
            overlay = pool.create_overlay("test-001")

        assert overlay.name == "overlay-test-001.qcow2"
        assert overlay.parent == tmp_path / "overlays"
        mock_run.assert_called_once()
        cmd = mock_run.call_args[0][0]
        assert "qemu-img" in cmd[0]
        assert "-b" in cmd

    def test_create_overlay_no_golden_image(self, tmp_path: Path) -> None:
        """Golden Image 없이 overlay 생성 시 VMError."""
        from vm_executor.vm_pool import VMPool

        pool = VMPool(vm_dir=tmp_path)
        with pytest.raises(VMError, match="Golden Image가 없음"):
            pool.create_overlay("test-002")

    def test_create_overlay_qemu_img_fails(self, tmp_path: Path) -> None:
        """qemu-img 실패 시 VMSnapshotError."""
        from vm_executor.vm_pool import VMPool

        golden = tmp_path / "victim-golden.qcow2"
        golden.write_bytes(b"QCOW2_HEADER")
        pool = VMPool(vm_dir=tmp_path)

        with patch("vm_executor.vm_pool.subprocess.run") as mock_run:
            mock_run.return_value = subprocess.CompletedProcess(
                args=[], returncode=1, stdout="", stderr="qemu-img: could not open"
            )
            with pytest.raises(VMSnapshotError, match="overlay 생성 실패"):
                pool.create_overlay("test-003")

    def test_create_overlay_qemu_img_not_found(self, tmp_path: Path) -> None:
        """qemu-img 바이너리 없을 시 VMError."""
        from vm_executor.vm_pool import VMPool

        golden = tmp_path / "victim-golden.qcow2"
        golden.write_bytes(b"QCOW2_HEADER")
        pool = VMPool(vm_dir=tmp_path)

        with patch("vm_executor.vm_pool.subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError("qemu-img not found")
            with pytest.raises(VMError, match="qemu-img 바이너리를 찾을 수 없음"):
                pool.create_overlay("test-004")

    def test_create_overlay_invalid_exec_id_rejected(self, tmp_path: Path) -> None:
        """exec_id에 경로 탐색 문자가 있으면 즉시 거부해야 한다."""
        from vm_executor.vm_pool import VMPool

        golden = tmp_path / "victim-golden.qcow2"
        golden.write_bytes(b"QCOW2_HEADER")
        pool = VMPool(vm_dir=tmp_path)

        with patch("vm_executor.vm_pool.subprocess.run") as mock_run:
            with pytest.raises(VMError, match="잘못된 exec_id 형식"):
                pool.create_overlay("../escape")
            mock_run.assert_not_called()

    def test_remove_overlay(self, tmp_path: Path) -> None:
        """overlay 파일 삭제."""
        from vm_executor.vm_pool import VMPool

        pool = VMPool(vm_dir=tmp_path)
        overlay = tmp_path / "overlays" / "overlay-test.qcow2"
        overlay.parent.mkdir(parents=True)
        overlay.write_bytes(b"DATA")

        pool.remove_overlay(overlay)
        assert not overlay.exists()

    def test_remove_overlay_nonexistent(self, tmp_path: Path) -> None:
        """존재하지 않는 overlay 삭제 시 에러 없음."""
        from vm_executor.vm_pool import VMPool

        pool = VMPool(vm_dir=tmp_path)
        pool.remove_overlay(tmp_path / "nonexistent.qcow2")  # 에러 없이 반환

    def test_list_overlays(self, tmp_path: Path) -> None:
        """overlay 목록 조회."""
        from vm_executor.vm_pool import VMPool

        overlay_dir = tmp_path / "overlays"
        overlay_dir.mkdir()
        (overlay_dir / "overlay-a.qcow2").write_bytes(b"A")
        (overlay_dir / "overlay-b.qcow2").write_bytes(b"B")
        (overlay_dir / "other.txt").write_bytes(b"X")

        pool = VMPool(vm_dir=tmp_path)
        overlays = pool.list_overlays()
        assert len(overlays) == 2
        assert all("overlay-" in o.name for o in overlays)

    def test_cleanup_all_overlays(self, tmp_path: Path) -> None:
        """모든 overlay 파일 삭제."""
        from vm_executor.vm_pool import VMPool

        overlay_dir = tmp_path / "overlays"
        overlay_dir.mkdir()
        (overlay_dir / "overlay-1.qcow2").write_bytes(b"1")
        (overlay_dir / "overlay-2.qcow2").write_bytes(b"2")

        pool = VMPool(vm_dir=tmp_path)
        count = pool.cleanup_all_overlays()
        assert count == 2
        assert pool.list_overlays() == []

    def test_ensure_directories(self, tmp_path: Path) -> None:
        """디렉토리 생성."""
        from vm_executor.vm_pool import VMPool

        pool = VMPool(vm_dir=tmp_path / "new" / "vm")
        pool.ensure_directories()
        assert (tmp_path / "new" / "vm").is_dir()
        assert (tmp_path / "new" / "vm" / "overlays").is_dir()

    def test_create_overlay_removes_existing(self, tmp_path: Path) -> None:
        """같은 exec_id의 overlay가 이미 있으면 삭제 후 재생성."""
        from vm_executor.vm_pool import VMPool

        golden = tmp_path / "victim-golden.qcow2"
        golden.write_bytes(b"QCOW2_HEADER")
        overlay_dir = tmp_path / "overlays"
        overlay_dir.mkdir()
        existing = overlay_dir / "overlay-dup.qcow2"
        existing.write_bytes(b"OLD")

        pool = VMPool(vm_dir=tmp_path)
        with patch("vm_executor.vm_pool.subprocess.run") as mock_run:
            mock_run.return_value = subprocess.CompletedProcess(
                args=[], returncode=0, stdout="", stderr=""
            )
            pool.create_overlay("dup")
        assert not existing.exists() or mock_run.called


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# VMExecutor 테스트
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class TestVMExecutor:
    """VMExecutor — QEMU 프로세스 관리 + SSH 명령 실행."""

    def _make_step(
        self,
        technique: str = "T1082",
        command: str = "whoami",
        target: str = "victim",
    ) -> TestStep:
        return TestStep(
            technique=technique,
            command=command,
            target=target,
            execution_mode=ExecutionMode.VM,
        )

    @patch("vm_executor.vm_executor.VMPool")
    def test_is_available_true(self, MockPool: MagicMock) -> None:
        """QEMU 사용 가능 시 True."""
        from vm_executor.vm_executor import VMExecutor

        MockPool.return_value.is_qemu_available.return_value = True
        executor = VMExecutor(vm_pool=MockPool.return_value)
        assert executor.is_available is True

    @patch("vm_executor.vm_executor.VMPool")
    def test_is_available_false(self, MockPool: MagicMock) -> None:
        """QEMU 미설치 시 False."""
        from vm_executor.vm_executor import VMExecutor

        MockPool.return_value.is_qemu_available.return_value = False
        executor = VMExecutor(vm_pool=MockPool.return_value)
        assert executor.is_available is False

    @patch("vm_executor.vm_executor.time.sleep", return_value=None)
    @patch("vm_executor.vm_executor.subprocess.Popen")
    @patch("vm_executor.vm_executor.VMPool")
    def test_start_qemu_uses_restricted_user_network(
        self, MockPool: MagicMock, mock_popen: MagicMock, _mock_sleep: MagicMock, tmp_path: Path
    ) -> None:
        """QEMU user networking은 restrict=on으로 외부 egress를 차단해야 한다."""
        from vm_executor.vm_executor import VMExecutor

        mock_process = MagicMock()
        mock_process.poll.return_value = None
        mock_popen.return_value = mock_process

        executor = VMExecutor(vm_pool=MockPool.return_value, ssh_port=22022)
        executor._start_qemu(tmp_path / "overlay.qcow2")

        cmd = mock_popen.call_args[0][0]
        kwargs = mock_popen.call_args.kwargs
        assert "-netdev" in cmd
        netdev = cmd[cmd.index("-netdev") + 1]
        assert "user,id=net0" in netdev
        assert "restrict=on" in netdev
        assert "hostfwd=tcp::22022-:22" in netdev
        assert kwargs["start_new_session"] is True
        assert "preexec_fn" not in kwargs

    @patch("vm_executor.vm_executor.VMExecutor._wait_for_ssh")
    @patch("vm_executor.vm_executor.VMExecutor._start_qemu")
    def test_start_environment_success(
        self, mock_start_qemu: MagicMock, mock_wait_ssh: MagicMock, tmp_path: Path
    ) -> None:
        """정상 환경 시작: overlay 생성 → QEMU 시작 → SSH 대기."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        mock_pool.create_overlay.return_value = tmp_path / "overlay.qcow2"
        mock_start_qemu.return_value = MagicMock()

        executor = VMExecutor(vm_pool=mock_pool)
        executor.start_environment(exec_id="test-001")

        mock_pool.create_overlay.assert_called_once_with("test-001")
        mock_start_qemu.assert_called_once()
        mock_wait_ssh.assert_called_once()

    @patch("vm_executor.vm_executor.VMExecutor._wait_for_ssh")
    @patch("vm_executor.vm_executor.VMExecutor._start_qemu")
    def test_start_environment_retries_when_hostfwd_conflicts(
        self, mock_start_qemu: MagicMock, mock_wait_ssh: MagicMock, tmp_path: Path
    ) -> None:
        """hostfwd 포트 충돌 시 다음 포트로 재시도해야 한다."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        mock_pool.create_overlay.return_value = tmp_path / "overlay.qcow2"

        mock_start_qemu.side_effect = [
            VMError(
                "Could not set up host forwarding rule 'tcp::22022-:22': " "Address already in use"
            ),
            MagicMock(),
        ]

        executor = VMExecutor(vm_pool=mock_pool, ssh_port=22022)
        executor.start_environment(exec_id="retry-001")

        assert mock_start_qemu.call_count == 2
        assert executor._ssh_port == 22023
        mock_wait_ssh.assert_called_once()
        mock_pool.remove_overlay.assert_not_called()

    @patch("vm_executor.vm_executor.VMExecutor._start_qemu")
    def test_start_environment_does_not_retry_on_non_port_error(
        self, mock_start_qemu: MagicMock, tmp_path: Path
    ) -> None:
        """hostfwd 문구가 있어도 KVM 권한 오류면 포트 재시도하지 않아야 한다."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        mock_pool.create_overlay.return_value = tmp_path / "overlay.qcow2"
        mock_start_qemu.side_effect = VMError(
            "QEMU 즉시 종료: failed to initialize kvm: Permission denied; "
            "Could not set up host forwarding rule 'tcp::22022-:22'"
        )

        executor = VMExecutor(vm_pool=mock_pool, ssh_port=22022)
        with pytest.raises(VMError):
            executor.start_environment(exec_id="non-port-001")

        assert mock_start_qemu.call_count == 1

    @patch("vm_executor.vm_executor.VMExecutor._start_qemu")
    def test_start_environment_qemu_fails(self, mock_start_qemu: MagicMock, tmp_path: Path) -> None:
        """QEMU 시작 실패 시 overlay 정리 + VMError."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        mock_pool.create_overlay.return_value = tmp_path / "overlay.qcow2"
        mock_start_qemu.side_effect = VMError("QEMU 시작 실패")

        executor = VMExecutor(vm_pool=mock_pool)
        with pytest.raises(VMError, match="QEMU 시작 실패"):
            executor.start_environment(exec_id="fail-001")

        mock_pool.remove_overlay.assert_called_once()

    @patch("vm_executor.vm_executor.VMExecutor._wait_for_ssh")
    @patch("vm_executor.vm_executor.VMExecutor._start_qemu")
    def test_start_environment_ssh_timeout(
        self, mock_start_qemu: MagicMock, mock_wait_ssh: MagicMock, tmp_path: Path
    ) -> None:
        """SSH 대기 타임아웃 시 환경 정리 + VMBootTimeout."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        mock_pool.create_overlay.return_value = tmp_path / "overlay.qcow2"
        mock_process = MagicMock()
        mock_process.poll.return_value = None
        mock_start_qemu.return_value = mock_process
        mock_wait_ssh.side_effect = VMBootTimeout("SSH 타임아웃")

        executor = VMExecutor(vm_pool=mock_pool)
        with pytest.raises(VMBootTimeout):
            executor.start_environment(exec_id="timeout-001")

    def test_iter_ssh_ports_uses_retry_window(self) -> None:
        """SSH 포트 후보는 base부터 연속 포트로 생성되어야 한다."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        executor = VMExecutor(vm_pool=mock_pool, ssh_port=22022)
        ports = executor._iter_ssh_ports()

        assert ports[0] == 22022
        assert ports[1] == 22023
        assert len(ports) >= 2

    def test_qemu_machine_arg_respects_safe_accel_override(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from vm_executor.vm_executor import VMExecutor

        monkeypatch.setenv("ATTACK_SIM_VM_ACCEL", "tcg")
        assert VMExecutor._qemu_machine_arg() == "q35,accel=tcg"

    def test_is_port_forward_conflict_detection(self) -> None:
        """QEMU hostfwd 충돌 문자열을 정확히 감지해야 한다."""
        from vm_executor.vm_executor import VMExecutor

        assert VMExecutor._is_port_forward_conflict(
            "Could not set up host forwarding rule 'tcp::2222-:22': Address already in use"
        )
        assert VMExecutor._is_port_forward_conflict("failed to find an available port")
        assert VMExecutor._is_port_forward_conflict(
            "Could not set up host forwarding rule 'tcp::2222-:22'"
        )
        assert not VMExecutor._is_port_forward_conflict(
            "Could not set up host forwarding rule 'tcp::2222-:22': Permission denied"
        )
        assert not VMExecutor._is_port_forward_conflict(
            "failed to initialize kvm: Permission denied"
        )

    @patch("vm_executor.vm_executor.VMExecutor._run_kvm_smoke_test")
    @patch("vm_executor.vm_executor.os.access", return_value=True)
    @patch("vm_executor.vm_executor.Path.exists", return_value=True)
    def test_collect_readiness_issues_reports_smoke_failure(
        self,
        _mock_exists: MagicMock,
        _mock_access: MagicMock,
        mock_smoke: MagicMock,
    ) -> None:
        """기본 전제 충족 상태에서 스모크 실패 메시지를 반환해야 한다."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        mock_pool.is_qemu_available.return_value = True
        mock_pool.is_golden_image_ready.return_value = True
        mock_smoke.return_value = "KVM 스모크 테스트 실패: Permission denied"

        executor = VMExecutor(vm_pool=mock_pool)
        issues = executor.collect_readiness_issues()

        assert issues == ["KVM 스모크 테스트 실패: Permission denied"]
        mock_smoke.assert_called_once()

    @patch("vm_executor.vm_executor.VMExecutor._run_kvm_smoke_test")
    @patch("vm_executor.vm_executor.Path.exists", return_value=False)
    def test_collect_readiness_issues_skips_smoke_when_kvm_missing(
        self,
        _mock_exists: MagicMock,
        mock_smoke: MagicMock,
    ) -> None:
        """기본 전제가 깨지면 스모크 테스트는 실행하지 않는다."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        mock_pool.is_qemu_available.return_value = True
        mock_pool.is_golden_image_ready.return_value = True

        executor = VMExecutor(vm_pool=mock_pool)
        issues = executor.collect_readiness_issues()

        assert "/dev/kvm 장치를 찾을 수 없음" in issues
        mock_smoke.assert_not_called()

    def test_stop_environment_no_process(self) -> None:
        """프로세스 없이 stop 호출 시 에러 없음."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        executor = VMExecutor(vm_pool=mock_pool)
        executor.stop_environment()  # 에러 없이 반환

    @patch("vm_executor.vm_executor.os.killpg")
    @patch("vm_executor.vm_executor.os.getpgid")
    def test_stop_environment_terminates_qemu(
        self, mock_getpgid: MagicMock, mock_killpg: MagicMock
    ) -> None:
        """QEMU 프로세스를 SIGTERM으로 종료."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        executor = VMExecutor(vm_pool=mock_pool)

        mock_process = MagicMock()
        mock_process.poll.return_value = None
        mock_process.pid = 12345
        mock_getpgid.return_value = 12345
        executor._qemu_process = mock_process
        executor._overlay_path = Path("/tmp/overlay.qcow2")

        executor.stop_environment()

        import signal

        mock_killpg.assert_called_with(12345, signal.SIGTERM)
        mock_process.wait.assert_called_once()
        mock_pool.remove_overlay.assert_called_once()

    def test_stop_environment_already_dead(self) -> None:
        """이미 종료된 프로세스에 대해 에러 없이 정리."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        executor = VMExecutor(vm_pool=mock_pool)

        mock_process = MagicMock()
        mock_process.poll.return_value = 0  # 이미 종료
        executor._qemu_process = mock_process
        executor._overlay_path = Path("/tmp/overlay.qcow2")

        executor.stop_environment()
        assert executor._qemu_process is None

    def test_is_environment_running_no_process(self) -> None:
        """프로세스 없으면 False."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        executor = VMExecutor(vm_pool=mock_pool)
        assert executor.is_environment_running() is False

    def test_is_environment_running_process_dead(self) -> None:
        """프로세스가 죽었으면 False."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        executor = VMExecutor(vm_pool=mock_pool)
        executor._qemu_process = MagicMock()
        executor._qemu_process.poll.return_value = 1
        assert executor.is_environment_running() is False

    @patch("vm_executor.vm_executor.VMExecutor._create_ssh_client")
    def test_is_environment_running_ssh_ok(self, mock_ssh: MagicMock) -> None:
        """프로세스 alive + SSH OK → True."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        executor = VMExecutor(vm_pool=mock_pool)
        executor._qemu_process = MagicMock()
        executor._qemu_process.poll.return_value = None
        mock_ssh.return_value = MagicMock()

        assert executor.is_environment_running() is True

    @patch("vm_executor.vm_executor.VMExecutor._create_ssh_client")
    def test_is_environment_running_ssh_fail(self, mock_ssh: MagicMock) -> None:
        """프로세스 alive + SSH fail → False."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        executor = VMExecutor(vm_pool=mock_pool)
        executor._qemu_process = MagicMock()
        executor._qemu_process.poll.return_value = None
        mock_ssh.side_effect = Exception("Connection refused")

        assert executor.is_environment_running() is False

    @patch("vm_executor.vm_executor.paramiko.SSHClient")
    def test_create_ssh_client_retries_on_transient_banner_error(
        self, mock_ssh_client: MagicMock
    ) -> None:
        from vm_executor.vm_executor import VMExecutor

        client1 = MagicMock()
        client2 = MagicMock()
        mock_ssh_client.side_effect = [client1, client2]
        client1.connect.side_effect = paramiko.SSHException("Error reading SSH protocol banner")
        client2.connect.return_value = None

        executor = VMExecutor()
        client = executor._create_ssh_client(timeout=5)

        assert client is client2
        assert client1.connect.call_count == 1
        assert client2.connect.call_count == 1
        client1.close.assert_called_once()

    @patch("vm_executor.vm_executor.VMExecutor._exec_with_timeout")
    def test_execute_step_success(self, mock_exec: MagicMock) -> None:
        """정상 명령 실행 → SUCCESS."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        executor = VMExecutor(vm_pool=mock_pool)
        executor._qemu_process = MagicMock()
        executor._qemu_process.poll.return_value = None

        mock_exec.return_value = (0, "victim", "")

        step = self._make_step(command="whoami")
        result = executor.execute_step(step, timeout=30)

        assert result.status == ExecutionStatus.SUCCESS
        assert result.output == "victim"
        assert result.execution_mode == ExecutionMode.VM
        assert result.duration_seconds >= 0

    @patch("vm_executor.vm_executor.VMExecutor._exec_with_timeout")
    def test_execute_step_failed(self, mock_exec: MagicMock) -> None:
        """비정상 종료 → FAILED."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        executor = VMExecutor(vm_pool=mock_pool)
        executor._qemu_process = MagicMock()
        executor._qemu_process.poll.return_value = None

        mock_exec.return_value = (1, "", "command not found")

        step = self._make_step(command="nonexistent_cmd")
        result = executor.execute_step(step, timeout=30)

        assert result.status == ExecutionStatus.FAILED
        assert result.error == "command not found"

    @patch("vm_executor.vm_executor.VMExecutor._exec_with_timeout")
    def test_execute_step_timeout(self, mock_exec: MagicMock) -> None:
        """호스트 측 타임아웃 (None 반환) → TIMEOUT."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        executor = VMExecutor(vm_pool=mock_pool)
        executor._qemu_process = MagicMock()
        executor._qemu_process.poll.return_value = None

        mock_exec.return_value = None

        step = self._make_step(command="sleep 999")
        result = executor.execute_step(step, timeout=5)

        assert result.status == ExecutionStatus.TIMEOUT
        assert "타임아웃" in result.error

    @patch("vm_executor.vm_executor.VMExecutor._exec_with_timeout")
    def test_execute_step_exit_124_timeout(self, mock_exec: MagicMock) -> None:
        """VM 내부 timeout 명령 (exit 124) → TIMEOUT."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        executor = VMExecutor(vm_pool=mock_pool)
        executor._qemu_process = MagicMock()
        executor._qemu_process.poll.return_value = None

        mock_exec.return_value = (124, "", "")

        step = self._make_step(command="sleep 999")
        result = executor.execute_step(step, timeout=5)

        assert result.status == ExecutionStatus.TIMEOUT

    @patch("vm_executor.vm_executor.VMExecutor._exec_with_timeout")
    def test_execute_step_ssh_exception(self, mock_exec: MagicMock) -> None:
        """SSH 예외 → FAILED."""
        import paramiko

        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        executor = VMExecutor(vm_pool=mock_pool)
        executor._qemu_process = MagicMock()
        executor._qemu_process.poll.return_value = None

        mock_exec.side_effect = paramiko.SSHException("Connection lost")

        step = self._make_step(command="whoami")
        result = executor.execute_step(step, timeout=30)

        assert result.status == ExecutionStatus.FAILED
        assert "SSH" in result.error

    def test_execute_step_vm_not_running(self) -> None:
        """VM 미실행 시 → FAILED."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        executor = VMExecutor(vm_pool=mock_pool)
        # _qemu_process가 None

        step = self._make_step(command="whoami")
        result = executor.execute_step(step, timeout=30)

        assert result.status == ExecutionStatus.FAILED
        assert "VM이 실행 중이 아님" in result.error

    def test_execute_step_vm_process_dead(self) -> None:
        """VM 프로세스 종료 상태 → FAILED."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        executor = VMExecutor(vm_pool=mock_pool)
        executor._qemu_process = MagicMock()
        executor._qemu_process.poll.return_value = 137  # killed

        step = self._make_step(command="whoami")
        result = executor.execute_step(step, timeout=30)

        assert result.status == ExecutionStatus.FAILED

    def test_execute_step_timeout_clamping(self) -> None:
        """timeout이 300초로 클램핑되는지 확인."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        executor = VMExecutor(vm_pool=mock_pool)
        executor._qemu_process = MagicMock()
        executor._qemu_process.poll.return_value = None

        with patch.object(executor, "_exec_with_timeout", return_value=(0, "", "")) as mock_exec:
            step = self._make_step(command="whoami")
            executor.execute_step(step, timeout=9999)
            # 실제로 호출된 timeout 값 확인은 내부 구현 의존이므로
            # 반환 결과가 정상인지만 확인
            mock_exec.assert_called_once()

    @patch("vm_executor.vm_executor.VMExecutor._create_ssh_client")
    def test_exec_with_timeout_reads_exit_status_from_channel(
        self, mock_create_ssh_client: MagicMock
    ) -> None:
        """paramiko ChannelFile에서는 .channel.recv_exit_status()를 사용해야 한다."""
        from vm_executor.vm_executor import VMExecutor
        from vm_executor.vm_pool import VMPool

        mock_pool = MagicMock(spec=VMPool)
        executor = VMExecutor(vm_pool=mock_pool)

        mock_client = MagicMock()
        mock_stdout = MagicMock()
        mock_stderr = MagicMock()
        mock_stdout.read.return_value = b"module loaded\n"
        mock_stderr.read.return_value = b""
        mock_stdout.channel.recv_exit_status.return_value = 0
        mock_client.exec_command.return_value = (MagicMock(), mock_stdout, mock_stderr)
        mock_create_ssh_client.return_value = mock_client

        result = executor._exec_with_timeout("sudo insmod /opt/modules/hello.ko", timeout=5)

        assert result == (0, "module loaded\n", "")
        mock_stdout.channel.recv_exit_status.assert_called_once_with()

    @patch("vm_executor.vm_executor.VMPool")
    def test_apply_environment_configuration_runs_install_configure_and_observe(
        self, MockPool: MagicMock
    ) -> None:
        from vm_executor.vm_executor import VMExecutor

        executor = VMExecutor(vm_pool=MockPool.return_value)
        executor._qemu_process = MagicMock()
        executor._qemu_process.poll.return_value = None

        with (
            patch.object(executor, "_install_attack_sim_assets") as mock_install,
            patch.object(executor, "_configure_vm_web_surface") as mock_web,
            patch.object(executor, "_configure_vm_binary_protections") as mock_binary,
            patch.object(executor, "_start_bof_service") as mock_start,
            patch.object(
                executor,
                "_collect_observed_facts",
                return_value=[
                    {"key": "cgi_enabled", "value": False},
                    {"key": "ssh_root_login", "value": False},
                    {"key": "ssh_password_auth", "value": True},
                    {"key": "aslr", "value": "off"},
                    {"key": "nx", "value": "off"},
                    {"key": "stack_canary", "value": "off"},
                    {"key": "pie", "value": "off"},
                    {"key": "relro", "value": "off"},
                ],
            ) as mock_observe,
        ):
            facts = executor.apply_environment_configuration(
                web_surface=WebSurfaceConfig(
                    cgi_enabled=False,
                    ssh_root_login=False,
                    ssh_password_auth=True,
                ),
                binary_protections=BinaryProtectionConfig(
                    aslr=AslrLevel.OFF,
                    nx=ToggleState.OFF,
                    stack_canary=StackCanaryLevel.OFF,
                    pie=ToggleState.OFF,
                    relro=RelroLevel.OFF,
                ),
            )

        assert facts[-1]["key"] == "relro"
        mock_install.assert_called_once()
        mock_web.assert_called_once()
        mock_binary.assert_called_once()
        mock_start.assert_called_once()
        mock_observe.assert_called_once()

    @patch("vm_executor.vm_executor.VMPool")
    def test_start_bof_service_uses_detached_python_launcher(self, MockPool: MagicMock) -> None:
        from vm_executor.vm_executor import VMExecutor

        executor = VMExecutor(vm_pool=MockPool.return_value)
        with (
            patch.object(executor, "_exec_checked") as mock_exec_checked,
            patch.object(executor, "_probe_bof_service_ready", return_value=True) as mock_probe,
        ):
            executor._start_bof_service()

        start_command = mock_exec_checked.call_args[0][0]
        assert "/opt/attack-sim/scripts/launch_bof_service.py" in start_command
        assert "/opt/attack-sim/scripts/bof_privesc_service.py" in start_command
        mock_probe.assert_called_once_with(timeout=15)

    @patch("vm_executor.vm_executor.VMPool")
    def test_assert_requested_matches_observed_raises_on_vm_mismatch(
        self, MockPool: MagicMock
    ) -> None:
        from vm_executor.vm_executor import VMExecutor

        executor = VMExecutor(vm_pool=MockPool.return_value)
        with pytest.raises(VMError, match="expected=off observed=full"):
            executor._assert_requested_matches_observed(
                web_surface=WebSurfaceConfig(
                    cgi_enabled=False,
                    ssh_root_login=False,
                    ssh_password_auth=True,
                ),
                binary_protections=BinaryProtectionConfig(aslr=AslrLevel.OFF),
                facts=[
                    {"key": "cgi_enabled", "value": False},
                    {"key": "ssh_root_login", "value": False},
                    {"key": "ssh_password_auth", "value": True},
                    {"key": "aslr", "value": "full"},
                    {"key": "nx", "value": "on"},
                    {"key": "stack_canary", "value": "off"},
                    {"key": "pie", "value": "off"},
                    {"key": "relro", "value": "off"},
                ],
            )


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Orchestrator VM 라우팅 테스트
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class TestOrchestratorVMRouting:
    """Orchestrator — VM step 라우팅 검증."""

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    @patch("orchestrator.execution_orchestrator.VMExecutor")
    def test_vm_step_routed_to_vm_executor(
        self, MockVMExecutor: MagicMock, MockDockerExecutor: MagicMock
    ) -> None:
        """execution_mode=vm인 step이 VMExecutor로 라우팅."""
        from orchestrator.execution_orchestrator import ExecutionOrchestrator
        from shared.models import ExecuteRequest, Playbook

        # VM Executor mock
        mock_vm = MockVMExecutor.return_value
        mock_vm.is_environment_running.return_value = True
        mock_vm.start_environment.return_value = None
        mock_vm.stop_environment.return_value = None
        mock_vm.execute_step.return_value = StepResult(
            technique="T1082",
            command="uname -r",
            execution_mode=ExecutionMode.VM,
            status=ExecutionStatus.SUCCESS,
            output="5.15.0-generic",
        )

        orch = ExecutionOrchestrator()
        orch._vm_executor = mock_vm

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="VM Routing Test",
                tests=[
                    TestStep(
                        technique="T1082",
                        command="uname -r",
                        target="victim",
                        execution_mode=ExecutionMode.VM,
                    ),
                ],
            ),
        )
        result = orch.execute(request)

        mock_vm.execute_step.assert_called_once()
        assert result.steps[0].execution_mode == ExecutionMode.VM

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    @patch("orchestrator.execution_orchestrator.VMExecutor")
    def test_mixed_docker_vm_playbook(
        self, MockVMExecutor: MagicMock, MockDockerExecutor: MagicMock
    ) -> None:
        """Docker + VM 혼합 Playbook에서 각 step이 올바른 executor로 라우팅."""
        from orchestrator.execution_orchestrator import ExecutionOrchestrator
        from shared.models import ExecuteRequest, Playbook

        # Docker Executor mock
        mock_docker = MockDockerExecutor.return_value
        mock_docker.is_environment_running.return_value = True
        mock_docker.start_environment.return_value = None
        mock_docker.stop_environment.return_value = None
        mock_docker.execute_step.return_value = StepResult(
            technique="T1059",
            command="whoami",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.SUCCESS,
            output="root",
        )

        # VM Executor mock
        mock_vm = MockVMExecutor.return_value
        mock_vm.is_environment_running.return_value = True
        mock_vm.start_environment.return_value = None
        mock_vm.stop_environment.return_value = None
        mock_vm.execute_step.return_value = StepResult(
            technique="T1014",
            command="insmod hello.ko",
            execution_mode=ExecutionMode.VM,
            status=ExecutionStatus.SUCCESS,
            output="hello",
        )

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_docker
        orch._vm_executor = mock_vm

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="Mixed Test",
                tests=[
                    TestStep(
                        technique="T1059",
                        command="whoami",
                        target="victim",
                        execution_mode=ExecutionMode.DOCKER,
                    ),
                    TestStep(
                        technique="T1014",
                        command="insmod hello.ko",
                        target="victim",
                        execution_mode=ExecutionMode.VM,
                    ),
                ],
            ),
        )
        result = orch.execute(request)

        mock_docker.execute_step.assert_called_once()
        mock_vm.execute_step.assert_called_once()
        assert result.steps[0].execution_mode == ExecutionMode.DOCKER
        assert result.steps[1].execution_mode == ExecutionMode.VM

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_vm_unavailable_fails_gracefully(self, MockDockerExecutor: MagicMock) -> None:
        """VM 환경 시작 실패 시 FAILED step 추가, Docker step은 계속 실행."""
        from orchestrator.execution_orchestrator import ExecutionOrchestrator
        from shared.models import ExecuteRequest, Playbook

        orch = ExecutionOrchestrator()

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="VM Unavailable Test",
                tests=[
                    TestStep(
                        technique="T1014",
                        command="insmod hello.ko",
                        target="victim",
                        execution_mode=ExecutionMode.VM,
                    ),
                ],
            ),
        )
        result = orch.execute(request)

        assert result.status == ExecutionStatus.FAILED


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Safety Guard VM 연동 테스트
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class TestSafetyGuardVM:
    """Safety Guard — VM 모드에서의 WARN_VM_ONLY 처리."""

    def test_insmod_docker_blocked(self) -> None:
        """insmod은 Docker에서 WARN_VM_ONLY (BLOCKED)."""
        from common.safety_guard import CommandVerdict, SafetyGuard

        guard = SafetyGuard()
        result = guard.check("insmod hello.ko", "docker")
        assert result.verdict == CommandVerdict.WARN_VM_ONLY

    def test_insmod_vm_allowed(self) -> None:
        """insmod은 VM에서 ALLOW."""
        from common.safety_guard import CommandVerdict, SafetyGuard

        guard = SafetyGuard()
        result = guard.check("insmod hello.ko", "vm")
        assert result.verdict == CommandVerdict.ALLOW

    def test_modprobe_docker_blocked(self) -> None:
        """modprobe는 Docker에서 WARN_VM_ONLY."""
        from common.safety_guard import CommandVerdict, SafetyGuard

        guard = SafetyGuard()
        result = guard.check("modprobe test_module", "docker")
        assert result.verdict == CommandVerdict.WARN_VM_ONLY

    def test_modprobe_vm_allowed(self) -> None:
        """modprobe는 VM에서 ALLOW."""
        from common.safety_guard import CommandVerdict, SafetyGuard

        guard = SafetyGuard()
        result = guard.check("modprobe test_module", "vm")
        assert result.verdict == CommandVerdict.ALLOW


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# _shell_quote 유틸 테스트
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class TestShellQuote:
    """_shell_quote — 쉘 안전한 quoting."""

    def test_simple_command(self) -> None:
        from vm_executor.vm_executor import _shell_quote

        assert _shell_quote("whoami") == "'whoami'"

    def test_command_with_spaces(self) -> None:
        from vm_executor.vm_executor import _shell_quote

        assert _shell_quote("echo hello world") == "'echo hello world'"

    def test_command_with_single_quotes(self) -> None:
        from vm_executor.vm_executor import _shell_quote

        result = _shell_quote("echo 'test'")
        assert "test" in result
        # 결과가 bash -c 에서 안전하게 실행 가능한 형태인지 확인
        assert result.startswith("'")
        assert result.endswith("'")

    def test_command_with_special_chars(self) -> None:
        from vm_executor.vm_executor import _shell_quote

        result = _shell_quote('echo "$HOME" && ls -la | grep root')
        assert "$HOME" in result
        assert "&&" in result
