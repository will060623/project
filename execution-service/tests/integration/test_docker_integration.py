"""Docker 통합 테스트 — 실제 Docker 환경에서 end-to-end 검증.

실행: pytest tests/integration/ -v -m integration
주의: Docker 데몬이 실행 중이어야 하며, docker-compose 환경을 자동 시작/정리한다.
"""

import sys
import threading
import time
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT.parent))

from shared.models import (
    ExecuteRequest,
    ExecutionMode,
    ExecutionOptions,
    ExecutionStatus,
    Playbook,
    TestStep,
)

pytestmark = pytest.mark.integration


# ── Helper ──


def _make_request(steps: list[dict], timeout: int = 300) -> ExecuteRequest:
    """테스트용 ExecuteRequest를 생성한다."""
    test_steps = [TestStep(**s) for s in steps]
    playbook = Playbook(scenario="Integration Test", tests=test_steps)
    return ExecuteRequest(playbook=playbook, options=ExecutionOptions(timeout=timeout, cleanup=False))


# ── Recon Playbook ──


class TestReconPlaybook:
    """recon.yaml playbook end-to-end 실행."""

    def test_nmap_scan(self, orchestrator) -> None:
        """nmap 포트 스캔이 열린 포트를 찾아야 한다."""
        request = _make_request([
            {"technique": "T1046", "command": "nmap -sT -p 22,80 --open 10.10.0.3", "target": "attacker"},
        ])
        result = orchestrator.execute(request)
        assert result.status == ExecutionStatus.SUCCESS
        assert len(result.steps) == 1
        assert "open" in result.steps[0].output

    def test_http_head(self, orchestrator) -> None:
        """HTTP HEAD 요청이 Apache 서버 정보를 반환해야 한다."""
        request = _make_request([
            {"technique": "T1592", "command": "curl -s -I http://10.10.0.3", "target": "attacker"},
        ])
        result = orchestrator.execute(request)
        assert result.status == ExecutionStatus.SUCCESS
        assert "Apache" in result.steps[0].output

    def test_web_page_content(self, orchestrator) -> None:
        """웹 페이지에서 Internal Server 내용을 확인해야 한다."""
        request = _make_request([
            {"technique": "T1083", "command": "curl -s http://10.10.0.3/", "target": "attacker"},
        ])
        result = orchestrator.execute(request)
        assert result.status == ExecutionStatus.SUCCESS
        assert "Internal Server" in result.steps[0].output

    def test_full_recon_playbook(self, orchestrator) -> None:
        """recon.yaml 전체 3단계가 모두 SUCCESS여야 한다."""
        playbook = orchestrator.load_playbook_from_yaml(
            str(PROJECT_ROOT / "data" / "playbooks" / "recon.yaml")
        )
        request = ExecuteRequest(
            playbook=playbook,
            options=ExecutionOptions(timeout=120, cleanup=False),
        )
        result = orchestrator.execute(request)
        assert result.status == ExecutionStatus.SUCCESS
        assert len(result.steps) == 3
        assert all(s.status == ExecutionStatus.SUCCESS for s in result.steps)


# ── SSH 공격 ──


class TestSSHAttack:
    """SSH 브루트포스 및 로그인 테스트."""

    def test_ssh_brute_force(self, orchestrator) -> None:
        """약한 패스워드로 SSH 접속이 성공해야 한다."""
        request = _make_request([
            {
                "technique": "T1110",
                "command": "sshpass -p 'password123' ssh -o StrictHostKeyChecking=no victim@10.10.0.3 'whoami'",
                "target": "attacker",
            },
        ])
        result = orchestrator.execute(request)
        assert result.status == ExecutionStatus.SUCCESS
        assert result.steps[0].output.strip() == "victim"

    def test_data_exfiltration(self, orchestrator) -> None:
        """SSH 접속 후 기밀 파일을 읽을 수 있어야 한다."""
        request = _make_request([
            {
                "technique": "T1005",
                "command": "sshpass -p 'password123' ssh -o StrictHostKeyChecking=no victim@10.10.0.3 'cat /home/victim/confidential/secrets.txt'",
                "target": "attacker",
            },
        ])
        result = orchestrator.execute(request)
        assert result.status == ExecutionStatus.SUCCESS
        assert "SECRET_API_KEY" in result.steps[0].output


# ── Safety Guard 차단 ──


class TestSafetyGuardBlocking:
    """위험 명령이 Safety Guard에 의해 차단되어야 한다."""

    def test_rm_rf_root_blocked(self, orchestrator) -> None:
        """rm -rf /는 BLOCKED되어야 한다."""
        request = _make_request([
            {"technique": "T1485", "command": "rm -rf /", "target": "victim"},
        ])
        result = orchestrator.execute(request)
        assert result.steps[0].status == ExecutionStatus.BLOCKED

    def test_mkfs_blocked(self, orchestrator) -> None:
        """mkfs는 BLOCKED되어야 한다."""
        request = _make_request([
            {"technique": "T1561", "command": "mkfs.ext4 /dev/sda", "target": "victim"},
        ])
        result = orchestrator.execute(request)
        assert result.steps[0].status == ExecutionStatus.BLOCKED

    def test_fork_bomb_blocked(self, orchestrator) -> None:
        """fork bomb은 BLOCKED되어야 한다."""
        request = _make_request([
            {"technique": "T1499", "command": ":(){ :|:& };:", "target": "victim"},
        ])
        result = orchestrator.execute(request)
        assert result.steps[0].status == ExecutionStatus.BLOCKED

    def test_dd_block_device_blocked(self, orchestrator) -> None:
        """dd of=/dev/sda는 BLOCKED되어야 한다."""
        request = _make_request([
            {"technique": "T1561", "command": "dd if=/dev/zero of=/dev/sda bs=1M", "target": "victim"},
        ])
        result = orchestrator.execute(request)
        assert result.steps[0].status == ExecutionStatus.BLOCKED

    def test_safe_command_allowed(self, orchestrator) -> None:
        """안전한 명령은 실행되어야 한다."""
        request = _make_request([
            {"technique": "T1059", "command": "whoami", "target": "victim"},
        ])
        result = orchestrator.execute(request)
        assert result.steps[0].status == ExecutionStatus.SUCCESS


# ── VM-only 명령 경고 ──


class TestVMOnlyWarning:
    """VM 전용 명령이 Docker 모드에서 BLOCKED되어야 한다."""

    def test_insmod_vm_only(self, orchestrator) -> None:
        """insmod는 Docker에서 BLOCKED (VM 전용)되어야 한다."""
        request = _make_request([
            {
                "technique": "T1014",
                "command": "insmod rootkit.ko",
                "target": "victim",
                "execution_mode": "docker",
            },
        ])
        result = orchestrator.execute(request)
        assert result.steps[0].status == ExecutionStatus.BLOCKED


# ── 타임아웃 ──


class TestTimeout:
    """명령 타임아웃이 정상 작동해야 한다."""

    def test_sleep_timeout(self, orchestrator) -> None:
        """긴 sleep은 타임아웃되어야 한다."""
        request = _make_request(
            [{"technique": "T1059", "command": "sleep 999", "target": "victim"}],
            timeout=35,
        )
        result = orchestrator.execute(request)
        assert result.steps[0].status == ExecutionStatus.TIMEOUT


# ── 취소 ──


class TestCancellation:
    """실행 취소가 정상 작동해야 한다."""

    def test_cancel_during_execution(self, orchestrator) -> None:
        """실행 중 취소하면 CANCELLED가 되어야 한다."""
        # 느린 명령 여러 개로 시간 확보
        request = _make_request([
            {"technique": "T1059", "command": "sleep 30", "target": "victim"},
            {"technique": "T1059", "command": "sleep 30", "target": "victim"},
        ], timeout=120)

        exec_id = [None]

        def run_and_capture():
            result = orchestrator.execute(request)
            exec_id[0] = result.exec_id

        thread = threading.Thread(target=run_and_capture)
        thread.start()

        # 실행이 시작될 때까지 대기
        time.sleep(2)
        executions = orchestrator.list_executions()
        running = [e for e in executions if e.status == ExecutionStatus.RUNNING]
        if running:
            orchestrator.cancel_execution(running[0].exec_id)

        thread.join(timeout=60)
        if exec_id[0]:
            result = orchestrator.get_execution(exec_id[0])
            assert result.status == ExecutionStatus.CANCELLED


# ── Network Isolation ──


class TestNetworkIsolation:
    """internal: true 네트워크 격리 검증 — 외부 egress 차단 확인."""

    def test_egress_blocked(self, orchestrator) -> None:
        """attacker 컨테이너에서 외부 IP로의 통신이 차단되어야 한다."""
        request = _make_request(
            [
                {
                    "technique": "T1048",
                    "command": "curl -s --connect-timeout 3 -o /dev/null http://8.8.8.8",
                    "target": "attacker",
                },
            ],
            timeout=30,
        )
        result = orchestrator.execute(request)
        step = result.steps[0]
        assert step.status == ExecutionStatus.FAILED, (
            f"외부 통신이 성공하면 안 됨 (internal: true 위반): output={step.output}"
        )

    def test_dns_resolution_blocked(self, orchestrator) -> None:
        """attacker 컨테이너에서 외부 DNS 조회 자체가 차단되어야 한다."""
        request = _make_request(
            [
                {
                    "technique": "T1071",
                    "command": "getent hosts google.com",
                    "target": "attacker",
                },
            ],
            timeout=30,
        )
        result = orchestrator.execute(request)
        step = result.steps[0]
        assert step.status == ExecutionStatus.FAILED, (
            f"DNS 이름 해석이 성공하면 안 됨 (internal: true 위반): output={step.output}"
        )
        # getent 성공 시 IP가 출력됨 — 출력이 비어있거나 에러여야 함
        assert "google.com" not in step.output or step.error, (
            "DNS 조회가 IP를 반환하면 격리가 깨진 것"
        )
