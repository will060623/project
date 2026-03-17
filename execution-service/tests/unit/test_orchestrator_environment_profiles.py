"""Environment profile behavior for the orchestrator."""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT.parent))

from shared.generation_contract import BinaryProtectionConfig, WebSurfaceConfig  # noqa: E402


class TestOrchestratorEnvironmentProfiles:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_setup_environment_uses_default_docker_profile(
        self, mock_docker_executor: MagicMock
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

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_setup_environment_can_switch_profile_when_idle(
        self, mock_docker_executor: MagicMock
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

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_get_environment_summary_includes_profile_and_facts(
        self, mock_docker_executor: MagicMock
    ) -> None:
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        mock_docker_executor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor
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
        assert env["status"] == "running"
        fact_keys = {fact["key"] for fact in env["facts"]}
        assert "cgi_enabled" in fact_keys
        assert "relro" in fact_keys
        assert env["binary_protections"]["observed"]["stack_canary"] == "strong"
