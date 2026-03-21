"""Environment profile behavior for the orchestrator."""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT.parent))

from shared.generation_contract import BinaryProtectionConfig, WebSurfaceConfig  # noqa: E402


class TestOrchestratorEnvironmentProfiles:
    @patch("orchestrator.execution_orchestrator.VMExecutor")
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_setup_environment_uses_default_docker_profile(
        self, mock_docker_executor: MagicMock, _mock_vm_executor: MagicMock
    ) -> None:
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = False
        mock_docker_executor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor
        mock_executor.apply_environment_configuration.return_value = [
            {"key": "cgi_enabled", "value": True},
            {"key": "ssh_password_auth", "value": True},
            {"key": "ssh_root_login", "value": True},
            {"key": "aslr", "value": "full"},
            {"key": "nx", "value": "off"},
            {"key": "stack_canary", "value": "off"},
            {"key": "pie", "value": "off"},
            {"key": "relro", "value": "off"},
        ]

        orch.setup_environment()

        mock_executor.start_environment.assert_called_once_with("docker_vulnerable")
        mock_executor.apply_environment_configuration.assert_called_once()

    @patch("orchestrator.execution_orchestrator.VMExecutor")
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_setup_environment_can_switch_profile_when_idle(
        self, mock_docker_executor: MagicMock, _mock_vm_executor: MagicMock
    ) -> None:
        mock_executor = MagicMock()
        mock_executor.is_environment_running.side_effect = [True, False]
        mock_docker_executor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor
        orch._docker_environment_profile = "docker_vulnerable"
        mock_executor.apply_environment_configuration.return_value = [
            {"key": "cgi_enabled", "value": False},
            {"key": "ssh_password_auth", "value": True},
            {"key": "ssh_root_login", "value": False},
            {"key": "aslr", "value": "full"},
            {"key": "nx", "value": "on"},
            {"key": "stack_canary", "value": "strong"},
            {"key": "pie", "value": "on"},
            {"key": "relro", "value": "full"},
        ]

        orch.setup_environment("docker_defended")

        mock_executor.stop_environment.assert_called_once()
        mock_executor.start_environment.assert_called_once_with("docker_defended")
        assert orch._docker_environment_profile == "docker_defended"

    @patch("orchestrator.execution_orchestrator.VMExecutor")
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_get_environment_summary_includes_profile_and_facts(
        self, mock_docker_executor: MagicMock, mock_vm_executor: MagicMock
    ) -> None:
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        mock_docker_executor.return_value = mock_executor
        mock_vm = MagicMock()
        mock_vm.is_environment_running.return_value = False
        mock_vm_executor.return_value = mock_vm

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor
        orch._vm_executor = mock_vm
        orch._docker_environment_profile = "docker_defended"
        orch._docker_web_surface = WebSurfaceConfig(
            cgi_enabled=False,
            ssh_root_login=False,
            ssh_password_auth=True,
        )
        orch._docker_binary_protections = BinaryProtectionConfig(
            nx="on",
            stack_canary="strong",
            pie="on",
            relro="full",
        )
        orch._docker_observed_facts = [
            {"key": "cgi_enabled", "value": False},
            {"key": "ssh_password_auth", "value": True},
            {"key": "ssh_root_login", "value": False},
            {"key": "aslr", "value": "full"},
            {"key": "nx", "value": "on"},
            {"key": "stack_canary", "value": "strong"},
            {"key": "pie", "value": "on"},
            {"key": "relro", "value": "full"},
        ]

        summary = orch.get_environment_summary()
        env = summary["environments"][0]

        assert env["profile"] == "docker_defended"
        assert env["target_id"] == "bof_privesc_demo"
        assert env["status"] == "running"
        fact_keys = {fact["key"] for fact in env["facts"]}
        assert "cgi_enabled" in fact_keys
        assert "relro" in fact_keys
        assert env["binary_protections"]["observed"]["stack_canary"] == "strong"
        assert summary["environments"][1]["id"] == "vm-default"
        assert summary["environments"][1]["status"] == "stopped"

    @patch("orchestrator.execution_orchestrator.VMExecutor")
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_setup_environment_tracks_custom_docker_target_id(
        self, mock_docker_executor: MagicMock, _mock_vm_executor: MagicMock
    ) -> None:
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = False
        mock_executor.apply_environment_configuration.return_value = [
            {"key": "target_id", "value": "juice_shop_admin"},
            {"key": "target_type", "value": "web_privilege_escalation"},
            {"key": "target_base_url", "value": "http://sim-juice-shop:3000"},
        ]
        mock_docker_executor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        orch.setup_environment(target_id="juice_shop_admin")

        mock_executor.apply_environment_configuration.assert_called_once()
        assert orch._docker_target_id == "juice_shop_admin"
        assert orch._docker_observed_facts[0]["key"] == "target_id"

    @patch("orchestrator.execution_orchestrator.VMExecutor")
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_setup_environment_uses_vm_profile_and_tracks_observed_facts(
        self, mock_docker_executor: MagicMock, mock_vm_executor: MagicMock
    ) -> None:
        mock_docker = MagicMock()
        mock_docker.is_environment_running.return_value = False
        mock_docker_executor.return_value = mock_docker

        mock_vm = MagicMock()
        mock_vm.is_environment_running.return_value = False
        mock_vm.apply_environment_configuration.return_value = [
            {"key": "cgi_enabled", "value": False},
            {"key": "ssh_password_auth", "value": True},
            {"key": "ssh_root_login", "value": False},
            {"key": "aslr", "value": "off"},
            {"key": "nx", "value": "off"},
            {"key": "stack_canary", "value": "off"},
            {"key": "pie", "value": "off"},
            {"key": "relro", "value": "off"},
        ]
        mock_vm_executor.return_value = mock_vm

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_docker
        orch._vm_executor = mock_vm

        orch.setup_environment("vm_vulnerable")

        mock_vm.start_environment.assert_called_once()
        exec_id = mock_vm.start_environment.call_args.kwargs["exec_id"]
        assert exec_id.startswith("vm-setup-")
        mock_vm.apply_environment_configuration.assert_called_once()
        assert orch._vm_environment_profile == "vm_vulnerable"
        assert orch._vm_observed_facts[-1]["key"] == "relro"

    @patch("orchestrator.execution_orchestrator.VMExecutor")
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_teardown_environment_supports_vm_default(
        self, mock_docker_executor: MagicMock, mock_vm_executor: MagicMock
    ) -> None:
        mock_docker = MagicMock()
        mock_docker_executor.return_value = mock_docker
        mock_vm = MagicMock()
        mock_vm_executor.return_value = mock_vm

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_docker
        orch._vm_executor = mock_vm
        orch._active_vm_executions = 1

        orch.teardown_environment("vm-default")

        mock_vm.stop_environment.assert_called_once()
