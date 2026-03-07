"""Orchestrator 및 Selector 단위 테스트."""

import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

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
    StepResult,
    TestStep,
)


# ── Selector 테스트 ──


class TestSelector:
    def test_explicit_docker(self) -> None:
        from orchestrator.selector import select_execution_mode

        mode = select_execution_mode("T1059", "whoami", ExecutionMode.DOCKER)
        assert mode == ExecutionMode.DOCKER

    def test_explicit_vm(self) -> None:
        from orchestrator.selector import select_execution_mode

        mode = select_execution_mode("T1059", "whoami", ExecutionMode.VM)
        assert mode == ExecutionMode.VM

    def test_vm_required_technique(self) -> None:
        from orchestrator.selector import select_execution_mode

        mode = select_execution_mode("T1068", "exploit", None)
        assert mode == ExecutionMode.VM

    def test_vm_required_technique_with_subtechnique(self) -> None:
        from orchestrator.selector import select_execution_mode

        mode = select_execution_mode("T1542.001", "bootkit_cmd", None)
        assert mode == ExecutionMode.VM

    def test_vm_keyword_insmod(self) -> None:
        from orchestrator.selector import select_execution_mode

        mode = select_execution_mode("T1059", "insmod evil.ko", None)
        assert mode == ExecutionMode.VM

    def test_vm_keyword_kernel(self) -> None:
        from orchestrator.selector import select_execution_mode

        mode = select_execution_mode("T1059", "kernel exploit", None)
        assert mode == ExecutionMode.VM

    def test_default_docker(self) -> None:
        from orchestrator.selector import select_execution_mode

        mode = select_execution_mode("T1059", "whoami", None)
        assert mode == ExecutionMode.DOCKER

    def test_nmap_is_docker(self) -> None:
        from orchestrator.selector import select_execution_mode

        mode = select_execution_mode("T1046", "nmap -sT 10.10.0.3", None)
        assert mode == ExecutionMode.DOCKER

    def test_auto_resolves_to_docker_for_normal_command(self) -> None:
        """AUTO 모드는 일반 명령에 대해 DOCKER로 해석되어야 한다."""
        from orchestrator.selector import select_execution_mode

        mode = select_execution_mode("T1059", "whoami", ExecutionMode.AUTO)
        assert mode == ExecutionMode.DOCKER

    def test_auto_resolves_to_vm_for_kernel_technique(self) -> None:
        """AUTO 모드는 커널 기법에 대해 VM으로 해석되어야 한다."""
        from orchestrator.selector import select_execution_mode

        mode = select_execution_mode("T1068", "exploit", ExecutionMode.AUTO)
        assert mode == ExecutionMode.VM

    def test_auto_resolves_to_vm_for_vm_keyword(self) -> None:
        """AUTO 모드는 VM 키워드 명령에 대해 VM으로 해석되어야 한다."""
        from orchestrator.selector import select_execution_mode

        mode = select_execution_mode("T1059", "insmod evil.ko", ExecutionMode.AUTO)
        assert mode == ExecutionMode.VM


# ── Orchestrator 테스트 ──


class TestOrchestrator:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_execute_success(self, MockDockerExecutor: MagicMock) -> None:
        """정상 playbook 실행 시 SUCCESS 반환."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        mock_executor.execute_step.return_value = StepResult(
            technique="T1059.001",
            command="whoami",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.SUCCESS,
            output="victim",
        )
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="Test",
                tests=[
                    TestStep(technique="T1059.001", command="whoami", target="victim"),
                ],
            ),
        )
        result = orch.execute(request)

        assert result.status == ExecutionStatus.SUCCESS
        assert len(result.steps) == 1
        assert result.steps[0].output == "victim"

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_blocked_command(self, MockDockerExecutor: MagicMock) -> None:
        """차단된 명령어는 BLOCKED 상태로 처리."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="Bad",
                tests=[
                    TestStep(technique="T1059", command="rm -rf /", target="victim"),
                ],
            ),
        )
        result = orch.execute(request)

        assert result.status == ExecutionStatus.FAILED
        assert result.steps[0].status == ExecutionStatus.BLOCKED

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_vm_step_not_implemented(self, MockDockerExecutor: MagicMock) -> None:
        """VM 단계는 미구현으로 FAILED 반환."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="VM Test",
                tests=[
                    TestStep(
                        technique="T1068",
                        command="./kernel_exploit",
                        target="victim",
                        execution_mode=ExecutionMode.VM,
                    ),
                ],
            ),
        )
        result = orch.execute(request)

        assert result.status == ExecutionStatus.FAILED
        # VM 환경 미구성 시 (Golden Image 없음 또는 QEMU 미설치) 적절한 에러 메시지
        vm_steps = [s for s in result.steps if s.execution_mode == ExecutionMode.VM]
        assert len(vm_steps) >= 1

    def test_load_playbook_from_yaml(self) -> None:
        """YAML 파일에서 Playbook 로드 테스트."""
        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        playbook_path = str(PROJECT_ROOT / "data" / "playbooks" / "recon.yaml")
        playbook = ExecutionOrchestrator.load_playbook_from_yaml(playbook_path)

        assert playbook.scenario == "Reconnaissance Simulation"
        assert len(playbook.tests) == 3
        assert playbook.tests[0].technique == "T1046"

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_get_execution(self, MockDockerExecutor: MagicMock) -> None:
        """실행 결과를 조회할 수 있는지 확인."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        mock_executor.execute_step.return_value = StepResult(
            technique="T1059.001",
            command="whoami",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.SUCCESS,
            output="victim",
        )
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="Test",
                tests=[TestStep(technique="T1059.001", command="whoami", target="victim")],
            ),
        )
        result = orch.execute(request)
        fetched = orch.get_execution(result.exec_id)

        assert fetched is not None
        assert fetched.exec_id == result.exec_id
        assert orch.get_execution("nonexistent") is None

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_playbook_timeout(self, MockDockerExecutor: MagicMock) -> None:
        """전체 playbook timeout이 초과되면 남은 step은 TIMEOUT 처리."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True

        def slow_execute(step, timeout=60):
            time.sleep(0.5)
            return StepResult(
                technique=step.technique,
                command=step.command,
                execution_mode=ExecutionMode.DOCKER,
                status=ExecutionStatus.SUCCESS,
                output="ok",
            )

        mock_executor.execute_step.side_effect = slow_execute
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="Timeout Test",
                tests=[
                    TestStep(technique="T1059", command="cmd1", target="victim"),
                    TestStep(technique="T1059", command="cmd2", target="victim"),
                    TestStep(technique="T1059", command="cmd3", target="victim"),
                ],
            ),
            options=ExecutionOptions(timeout=1, cleanup=False),
        )
        result = orch.execute(request)

        # timeout=1초, 각 step 0.5초 → 2~3번째 step에서 timeout
        timeout_steps = [s for s in result.steps if s.status == ExecutionStatus.TIMEOUT]
        assert len(timeout_steps) > 0, "timeout된 step이 하나 이상 있어야 함"
        assert result.status == ExecutionStatus.FAILED

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_per_step_timeout_bounded(self, MockDockerExecutor: MagicMock) -> None:
        """per-step timeout이 전체 timeout / step 수로 적절히 분배되는지 확인."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        mock_executor.execute_step.return_value = StepResult(
            technique="T1059",
            command="whoami",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.SUCCESS,
            output="root",
        )
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="Timeout Bound",
                tests=[
                    TestStep(technique="T1059", command="whoami", target="victim"),
                    TestStep(technique="T1059", command="id", target="victim"),
                ],
            ),
            options=ExecutionOptions(timeout=120, cleanup=False),
        )
        orch.execute(request)

        # execute_step에 전달된 timeout 값 확인
        for call in mock_executor.execute_step.call_args_list:
            step_timeout = call.kwargs.get("timeout", call.args[1] if len(call.args) > 1 else None)
            assert step_timeout is not None
            assert step_timeout <= 120, "per-step timeout이 전체 timeout보다 클 수 없음"
