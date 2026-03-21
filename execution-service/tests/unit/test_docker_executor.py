"""Docker Executor 단위 테스트 (mock 기반)."""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT.parent))

from shared.exceptions import DockerError  # noqa: E402
from shared.generation_contract import (  # noqa: E402
    BinaryProtectionConfig,
    RelroLevel,
    StackCanaryLevel,
    ToggleState,
    WebSurfaceConfig,
)
from shared.models import ExecutionMode, ExecutionStatus, TestStep  # noqa: E402


class TestDockerExecutor:
    """DockerExecutor mock 테스트."""

    @patch("docker.from_env")
    def test_execute_step_success(self, mock_from_env: MagicMock) -> None:
        """명령 실행 성공 시 SUCCESS를 반환하는지 확인."""
        # Mock 설정
        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True

        mock_container = MagicMock()
        mock_client.containers.get.return_value = mock_container
        mock_container.status = "running"
        mock_container.exec_run.return_value = MagicMock(
            exit_code=0,
            output=(b"victim\n", b""),
        )

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()
        step = TestStep(technique="T1059.001", command="whoami", target="victim")
        result = executor.execute_step(step)

        assert result.status == ExecutionStatus.SUCCESS
        assert result.output == "victim"
        assert result.execution_mode == ExecutionMode.DOCKER

    @patch("docker.from_env")
    def test_execute_step_failure(self, mock_from_env: MagicMock) -> None:
        """명령 실행 실패 시 FAILED를 반환하는지 확인."""
        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True

        mock_container = MagicMock()
        mock_client.containers.get.return_value = mock_container
        mock_container.status = "running"
        mock_container.exec_run.return_value = MagicMock(
            exit_code=1,
            output=(b"", b"command not found\n"),
        )

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()
        step = TestStep(technique="T1059.001", command="invalid_cmd", target="attacker")
        result = executor.execute_step(step)

        assert result.status == ExecutionStatus.FAILED
        assert "command not found" in result.error

    @patch("docker.from_env")
    def test_execute_step_container_not_found(self, mock_from_env: MagicMock) -> None:
        """컨테이너가 없을 때 FAILED를 반환하는지 확인."""
        import docker.errors

        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True
        mock_client.containers.get.side_effect = docker.errors.NotFound("not found")

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()
        step = TestStep(technique="T1059.001", command="whoami", target="victim")
        result = executor.execute_step(step)

        assert result.status == ExecutionStatus.FAILED
        assert "찾을 수 없음" in result.error

    @patch("docker.from_env")
    def test_is_environment_running(self, mock_from_env: MagicMock) -> None:
        """환경이 실행 중인지 확인하는 메서드 테스트."""
        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True

        mock_container = MagicMock()
        mock_container.status = "running"
        mock_client.containers.get.return_value = mock_container

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()
        assert executor.is_environment_running() is True

    @patch("docker.from_env")
    def test_is_environment_not_running(self, mock_from_env: MagicMock) -> None:
        """환경이 실행 중이 아닐 때 False를 반환하는지 확인."""
        import docker.errors

        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True
        mock_client.containers.get.side_effect = docker.errors.NotFound("not found")

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()
        assert executor.is_environment_running() is False

    @patch("docker.from_env")
    def test_resolve_container_attacker(self, mock_from_env: MagicMock) -> None:
        """target=attacker가 sim-attacker로 변환되는지 확인."""
        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()
        assert executor._resolve_container("attacker") == "sim-attacker"
        assert executor._resolve_container("victim") == "sim-victim"

    @patch("docker.from_env")
    def test_execute_step_none_output(self, mock_from_env: MagicMock) -> None:
        """exec_result.output이 None이어도 크래시 없이 처리해야 한다."""
        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True

        mock_container = MagicMock()
        mock_client.containers.get.return_value = mock_container
        mock_container.status = "running"
        mock_container.exec_run.return_value = MagicMock(
            exit_code=0,
            output=None,  # output이 None인 경우
        )

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()
        step = TestStep(technique="T1059", command="true", target="victim")
        result = executor.execute_step(step)

        assert result.status == ExecutionStatus.SUCCESS
        assert result.output == ""
        assert result.error == ""

    @patch("docker.from_env")
    def test_stop_environment_logs_failure(self, mock_from_env: MagicMock) -> None:
        """stop_environment 실패 시 로깅만 하고 예외를 발생시키지 않아야 한다."""
        from unittest.mock import patch as patch2

        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()

        mock_result = MagicMock()
        mock_result.returncode = 1
        mock_result.stderr = "error"

        with patch2("subprocess.run", return_value=mock_result):
            executor.stop_environment()  # 예외 없이 완료

    @patch("docker.from_env")
    def test_timeout_clamped_to_minimum(self, mock_from_env: MagicMock) -> None:
        """timeout이 0이나 음수여도 최소 1로 클램핑되어야 한다."""
        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True

        mock_container = MagicMock()
        mock_client.containers.get.return_value = mock_container
        mock_container.status = "running"
        mock_container.exec_run.return_value = MagicMock(
            exit_code=0,
            output=(b"ok\n", b""),
        )

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()
        step = TestStep(technique="T1059", command="echo ok", target="victim")
        result = executor.execute_step(step, timeout=0)

        assert result.status == ExecutionStatus.SUCCESS
        # exec_run에 전달된 cmd에서 timeout 값이 1 이상이어야 함
        call_args = mock_container.exec_run.call_args
        cmd = call_args[1]["cmd"] if "cmd" in call_args[1] else call_args[0][0]
        # cmd = ["timeout", "1", "bash", "-c", ...]
        assert cmd[1] == "1", f"timeout이 {cmd[1]}이면 안 됨 (최소 1)"

    @patch("docker.from_env")
    def test_unknown_target_raises_error(self, mock_from_env: MagicMock) -> None:
        """알 수 없는 target은 ValueError를 발생시켜야 한다."""
        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()
        with pytest.raises(ValueError, match="알 수 없는 target"):
            executor._resolve_container("database")
        # 유효한 target은 정상 동작
        assert executor._resolve_container("victim") == "sim-victim"
        assert executor._resolve_container("attacker") == "sim-attacker"

    @patch("docker.from_env")
    def test_compose_base_cmd_accepts_docker_compose_v2(self, mock_from_env: MagicMock) -> None:
        """docker-compose가 없어도 docker compose(v2)를 허용해야 한다."""
        from unittest.mock import patch as patch2

        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()
        with patch2("docker_executor.docker_executor.shutil.which") as mock_which:
            mock_which.side_effect = (
                lambda name: None if name == "docker-compose" else "/usr/bin/docker"
            )
            assert executor._compose_base_cmd() == ["docker", "compose"]

    @patch("docker.from_env")
    def test_start_environment_waits_for_service_readiness(self, mock_from_env: MagicMock) -> None:
        """컨테이너 실행 상태뿐 아니라 victim 서비스 readiness까지 대기해야 한다."""
        from unittest.mock import patch as patch2

        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()
        mock_result = MagicMock(returncode=0, stderr="")

        with (
            patch2.object(executor, "_run_compose", return_value=mock_result),
            patch2.object(
                executor,
                "is_environment_running",
                side_effect=[False, True],
            ),
            patch2.object(executor, "_wait_for_service_readiness") as mock_wait,
        ):
            executor.start_environment()
            mock_wait.assert_called_once()

    @patch("docker.from_env")
    def test_start_environment_passes_profile_to_compose(self, mock_from_env: MagicMock) -> None:
        """start_environment는 victim profile 환경변수를 compose에 전달해야 한다."""
        from unittest.mock import patch as patch2

        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()
        mock_result = MagicMock(returncode=0, stderr="")

        with (
            patch2.object(executor, "_run_compose", return_value=mock_result) as mock_run_compose,
            patch2.object(executor, "is_environment_running", return_value=True),
            patch2.object(executor, "_wait_for_service_readiness"),
        ):
            executor.start_environment("docker_defended")

        assert mock_run_compose.call_args.kwargs["extra_env"] == {
            "ATTACK_SIM_ENV_PROFILE": "docker_defended"
        }

    @patch("docker.from_env")
    def test_start_environment_retries_after_containerconfig_recreate_bug(
        self,
        mock_from_env: MagicMock,
    ) -> None:
        from unittest.mock import patch as patch2

        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()
        failing = MagicMock(returncode=1, stderr="ERROR: for victim 'ContainerConfig'")
        cleanup = MagicMock(returncode=0, stderr="")
        success = MagicMock(returncode=0, stderr="")

        with (
            patch2.object(
                executor,
                "_run_compose",
                side_effect=[failing, cleanup, success],
            ) as mock_run_compose,
            patch2.object(executor, "is_environment_running", return_value=True),
            patch2.object(executor, "_wait_for_service_readiness"),
        ):
            executor.start_environment()

        assert mock_run_compose.call_args_list[0].args[0] == ["up", "-d"]
        assert mock_run_compose.call_args_list[1].args[0] == ["down", "-v"]
        assert mock_run_compose.call_args_list[2].args[0] == ["up", "-d"]

    @patch("docker.from_env")
    def test_start_environment_timeout_includes_container_statuses(
        self,
        mock_from_env: MagicMock,
    ) -> None:
        """컨테이너가 올라오지 않으면 상태 요약을 포함한 오류를 반환해야 한다."""
        from unittest.mock import patch as patch2

        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()
        mock_result = MagicMock(returncode=0, stderr="")

        with (
            patch2.object(executor, "_run_compose", return_value=mock_result),
            patch2.object(executor, "is_environment_running", return_value=False),
            patch2.object(
                executor,
                "_container_statuses",
                return_value={"sim-attacker": "created", "sim-victim": "missing"},
            ),
            patch2("docker_executor.docker_executor.time.sleep", return_value=None),
            patch2(
                "docker_executor.docker_executor.time.monotonic",
                side_effect=[0.0, 10.0, 20.0, 30.0, 40.0, 61.0],
            ),
            pytest.raises(Exception, match="sim-attacker.*created"),
        ):
            executor.start_environment()

    @patch("docker.from_env")
    def test_probe_from_attacker_treats_exit_code_zero_as_ready(
        self, mock_from_env: MagicMock
    ) -> None:
        """probe 성공(exit_code=0)을 truthy fallback 때문에 실패 처리하면 안 된다."""
        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True

        mock_container = MagicMock()
        mock_client.containers.get.return_value = mock_container
        mock_container.exec_run.return_value = MagicMock(exit_code=0)

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()
        assert executor._probe_from_attacker("echo ready") is True

    @patch("docker.from_env")
    def test_assert_requested_matches_observed_passes_on_exact_match(
        self, mock_from_env: MagicMock
    ) -> None:
        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()
        executor._assert_requested_matches_observed(
            web_surface=WebSurfaceConfig(
                cgi_enabled=False,
                ssh_root_login=False,
                ssh_password_auth=True,
            ),
            binary_protections=BinaryProtectionConfig(
                nx=ToggleState.ON,
                stack_canary=StackCanaryLevel.STRONG,
                pie=ToggleState.ON,
                relro=RelroLevel.FULL,
            ),
            facts=[
                {"key": "cgi_enabled", "value": False},
                {"key": "ssh_root_login", "value": False},
                {"key": "ssh_password_auth", "value": True},
                {"key": "aslr", "value": "full"},
                {"key": "nx", "value": "on"},
                {"key": "stack_canary", "value": "strong"},
                {"key": "pie", "value": "on"},
                {"key": "relro", "value": "full"},
            ],
        )

    @patch("docker.from_env")
    def test_assert_requested_matches_observed_raises_on_mismatch(
        self, mock_from_env: MagicMock
    ) -> None:
        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()
        with pytest.raises(DockerError, match="expected=on observed=off"):
            executor._assert_requested_matches_observed(
                web_surface=WebSurfaceConfig(
                    cgi_enabled=True,
                    ssh_root_login=True,
                    ssh_password_auth=True,
                ),
                binary_protections=BinaryProtectionConfig(nx=ToggleState.ON),
                facts=[
                    {"key": "cgi_enabled", "value": True},
                    {"key": "ssh_root_login", "value": True},
                    {"key": "ssh_password_auth", "value": True},
                    {"key": "aslr", "value": "full"},
                    {"key": "nx", "value": "off"},
                    {"key": "stack_canary", "value": "off"},
                    {"key": "pie", "value": "off"},
                    {"key": "relro", "value": "off"},
                ],
            )

    @patch("docker.from_env")
    def test_apply_environment_configuration_switches_to_juice_shop_target(
        self, mock_from_env: MagicMock
    ) -> None:
        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()
        with (
            patch.object(executor, "_ensure_juice_shop_target") as mock_ensure,
            patch.object(
                executor,
                "_collect_juice_shop_facts",
                return_value=[{"key": "target_id", "value": "juice_shop_admin"}],
            ) as mock_collect,
        ):
            facts = executor.apply_environment_configuration(
                web_surface=WebSurfaceConfig(),
                binary_protections=BinaryProtectionConfig(),
                target_id="juice_shop_admin",
            )

        mock_ensure.assert_called_once()
        mock_collect.assert_called_once()
        assert facts[0]["value"] == "juice_shop_admin"

    @patch("docker.from_env")
    def test_collect_juice_shop_facts_exposes_api_and_ui_markers(
        self, mock_from_env: MagicMock
    ) -> None:
        mock_client = MagicMock()
        mock_from_env.return_value = mock_client
        mock_client.ping.return_value = True

        from docker_executor.docker_executor import DockerExecutor

        executor = DockerExecutor()
        with patch.object(executor, "_probe_from_attacker", return_value=True):
            facts = executor._collect_juice_shop_facts(
                {
                    "id": "juice_shop_admin",
                    "target_type": "web_privilege_escalation",
                    "default_entry_url": "http://sim-juice-shop:3000",
                    "target_host": "sim-juice-shop",
                    "login_endpoint": "/rest/user/login",
                    "admin_verify_api_path": "/rest/user/authentication-details/",
                    "admin_verify_api_method": "GET",
                    "admin_ui_path": "/#/administration",
                    "admin_ui_success_text": "Administration",
                    "admin_ui_supporting_text": "Registered Users",
                }
            )

        by_key = {fact["key"]: fact["value"] for fact in facts}
        assert by_key["juice_shop_admin_verify_api_path"] == "/rest/user/authentication-details/"
        assert by_key["juice_shop_admin_ui_title"] == "Administration"
        assert by_key["juice_shop_admin_ui_section"] == "Registered Users"
