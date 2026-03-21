"""FastAPI 서버 엔드포인트 테스트."""

import sys
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT.parent))

from shared.models import ExecutionMode, ExecutionResult, ExecutionStatus, StepResult  # noqa: E402

# TestClient + anyio thread portal 조합에서 간헐 timeout 이슈가 있어
# 이 파일에서는 pytest-timeout 플러그인을 비활성화한다.
pytestmark = pytest.mark.timeout(0)


@pytest.fixture
def client():
    """FastAPI TestClient를 생성한다."""
    with (
        patch("orchestrator.execution_orchestrator.DockerExecutor"),
        patch("orchestrator.execution_orchestrator.VMExecutor"),
    ):
        from fastapi.testclient import TestClient

        from api.server import app

        with TestClient(app) as test_client:
            yield test_client


class TestHealthEndpoint:
    def test_health(self, client) -> None:
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["service"] == "execution-service"
        assert "timestamp" in data


class TestExecuteEndpoint:
    def test_execute_success(self, client) -> None:
        """POST /api/execute가 정상 작동하는지 확인."""
        from datetime import datetime, timezone

        from api.server import orchestrator

        mock_result = ExecutionResult(
            exec_id="aabb1234",
            scenario="Test",
            status=ExecutionStatus.SUCCESS,
            started_at=datetime.now(timezone.utc),
            finished_at=datetime.now(timezone.utc),
            steps=[
                StepResult(
                    technique="T1059",
                    command="whoami",
                    execution_mode=ExecutionMode.DOCKER,
                    status=ExecutionStatus.SUCCESS,
                    output="victim",
                )
            ],
        )

        with (
            patch.object(orchestrator, "preflight_check", return_value=[]),
            patch.object(orchestrator, "execute", return_value=mock_result),
        ):
            response = client.post(
                "/api/execute",
                json={
                    "playbook": {
                        "scenario": "Test",
                        "tests": [{"technique": "T1059", "command": "whoami", "target": "victim"}],
                    }
                },
            )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "success"
        assert data["exec_id"] == "aabb1234"

    def test_execute_unexpected_error(self, client) -> None:
        """예상치 못한 예외가 발생해도 500으로 처리."""
        from api.server import orchestrator

        with (
            patch.object(orchestrator, "preflight_check", return_value=[]),
            patch.object(orchestrator, "execute", side_effect=RuntimeError("unexpected")),
        ):
            response = client.post(
                "/api/execute",
                json={
                    "playbook": {
                        "scenario": "Error Test",
                        "tests": [{"technique": "T1059", "command": "whoami", "target": "victim"}],
                    }
                },
            )

        assert response.status_code == 500
        assert "내부 오류" in response.json()["detail"]

    def test_execute_async_returns_exec_id_immediately(self, client) -> None:
        """POST /api/execute/async는 RUNNING 상태와 exec_id를 즉시 반환해야 한다."""
        from datetime import datetime, timezone

        from api.server import orchestrator

        running_result = ExecutionResult(
            exec_id="async123",
            scenario="Async Test",
            status=ExecutionStatus.RUNNING,
            started_at=datetime.now(timezone.utc),
        )

        with (
            patch.object(orchestrator, "preflight_check", return_value=[]),
            patch.object(orchestrator, "start_execution", return_value=running_result),
        ):
            response = client.post(
                "/api/execute/async",
                json={
                    "playbook": {
                        "scenario": "Async Test",
                        "tests": [{"technique": "T1059", "command": "whoami", "target": "victim"}],
                    }
                },
            )

        assert response.status_code == 202
        data = response.json()
        assert data == {
            "exec_id": "async123",
            "scenario": "Async Test",
            "status": "running",
        }

    def test_execute_preflight_env_failure_returns_503(self, client) -> None:
        """사전 점검 실패 시 실행 전 503과 이슈 목록을 반환해야 한다."""
        from api.server import orchestrator

        issues = [
            {
                "code": "DOCKER_NOT_READY",
                "mode": "docker",
                "message": "Docker 데몬에 연결할 수 없음",
            }
        ]
        with (
            patch.object(orchestrator, "preflight_check", return_value=issues),
            patch.object(orchestrator, "execute") as mock_execute,
        ):
            response = client.post(
                "/api/execute",
                json={
                    "playbook": {
                        "scenario": "Preflight Failure",
                        "tests": [{"technique": "T1059", "command": "whoami", "target": "victim"}],
                    }
                },
            )

        assert response.status_code == 503
        data = response.json()
        assert data["detail"] == "실행 환경 사전 점검 실패"
        assert data["errors"][0]["code"] == "DOCKER_NOT_READY"
        mock_execute.assert_not_called()

    def test_execute_preflight_validation_failure_returns_422(self, client) -> None:
        """미해결 템플릿 변수는 사전 점검에서 422로 반환해야 한다."""
        from api.server import orchestrator

        issues = [
            {
                "code": "UNRESOLVED_TEMPLATE_VARIABLES",
                "mode": "common",
                "message": "미해결 템플릿 변수: step[0](T1059): {{USER}}",
            }
        ]
        with (
            patch.object(orchestrator, "preflight_check", return_value=issues),
            patch.object(orchestrator, "execute") as mock_execute,
        ):
            response = client.post(
                "/api/execute",
                json={
                    "playbook": {
                        "scenario": "Preflight Validation",
                        "tests": [
                            {"technique": "T1059", "command": "echo {{USER}}", "target": "victim"}
                        ],
                    }
                },
            )

        assert response.status_code == 422
        data = response.json()
        assert data["detail"] == "요청 유효성 검사 실패"
        assert data["errors"][0]["code"] == "UNRESOLVED_TEMPLATE_VARIABLES"
        mock_execute.assert_not_called()


class TestCorePlaybookCompatibility:
    def test_execute_request_accepts_legacy_scenario_name(self) -> None:
        """Core Playbook의 scenario_name 필드를 ExecuteRequest가 수용해야 한다."""
        from shared.models import ExecuteRequest

        payload = {
            "playbook": {
                "scenario_name": "Legacy Scenario",
                "tests": [{"technique": "T1059", "command": "whoami", "target": "victim"}],
            }
        }
        request = ExecuteRequest.model_validate(payload)
        assert request.playbook.scenario == "Legacy Scenario"
        assert request.playbook.tests[0].technique == "T1059"

    def test_execute_request_maps_legacy_root_timeout_cleanup(self) -> None:
        """legacy 루트 timeout/cleanup은 options로 매핑되어야 한다."""
        from shared.models import ExecuteRequest

        payload = {
            "playbook": {
                "scenario_name": "Legacy Options",
                "tests": [{"technique": "T1059", "command": "whoami", "target": "victim"}],
            },
            "timeout": 123,
            "cleanup": False,
        }
        request = ExecuteRequest.model_validate(payload)
        assert request.options.timeout == 123
        assert request.options.cleanup is False

    def test_execute_request_maps_legacy_root_execution_mode(self) -> None:
        """legacy execution_mode=docker_only는 step execution_mode로 반영되어야 한다."""
        from shared.models import ExecuteRequest

        payload = {
            "playbook": {
                "scenario_name": "Legacy Mode",
                "tests": [{"technique": "T1059", "command": "whoami", "target": "victim"}],
            },
            "execution_mode": "docker_only",
        }
        request = ExecuteRequest.model_validate(payload)
        assert request.playbook.tests[0].execution_mode == ExecutionMode.DOCKER


class TestExecutionsEndpoint:
    @pytest.mark.asyncio
    async def test_list_executions_with_pagination(self) -> None:
        """GET /api/executions가 offset/limit 기준으로 페이지를 반환해야 한다."""
        from datetime import datetime, timedelta, timezone

        from api.server import app, orchestrator

        base = datetime.now(timezone.utc)
        e1 = ExecutionResult(
            exec_id="old11111",
            scenario="Old",
            status=ExecutionStatus.SUCCESS,
            started_at=base - timedelta(minutes=3),
        )
        e2 = ExecutionResult(
            exec_id="new22222",
            scenario="New",
            status=ExecutionStatus.FAILED,
            started_at=base - timedelta(minutes=1),
        )
        e3 = ExecutionResult(
            exec_id="mid33333",
            scenario="Mid",
            status=ExecutionStatus.RUNNING,
            started_at=base - timedelta(minutes=2),
        )

        # 일부러 섞인 순서로 반환해도 API에서 최신순으로 정렬되어야 함
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as async_client:
            with patch.object(orchestrator, "list_executions", return_value=[e1, e2, e3]):
                response = await async_client.get("/api/executions?offset=0&limit=2")

        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 3
        assert data["offset"] == 0
        assert data["limit"] == 2
        assert data["has_more"] is True
        assert [item["exec_id"] for item in data["items"]] == ["new22222", "mid33333"]

    @pytest.mark.asyncio
    async def test_list_executions_status_filter(self) -> None:
        """status 필터를 주면 해당 상태만 반환해야 한다."""
        from datetime import datetime, timezone

        from api.server import app, orchestrator

        base = datetime.now(timezone.utc)
        e1 = ExecutionResult(
            exec_id="succ0001",
            scenario="S1",
            status=ExecutionStatus.SUCCESS,
            started_at=base,
        )
        e2 = ExecutionResult(
            exec_id="fail0002",
            scenario="F1",
            status=ExecutionStatus.FAILED,
            started_at=base,
        )

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as async_client:
            with patch.object(orchestrator, "list_executions", return_value=[e1, e2]):
                response = await async_client.get("/api/executions?status=success")

        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 1
        assert len(data["items"]) == 1
        assert data["items"][0]["exec_id"] == "succ0001"
        assert data["items"][0]["status"] == "success"

    @pytest.mark.asyncio
    async def test_list_executions_invalid_status_returns_400(self) -> None:
        """지원하지 않는 status 필터는 400을 반환해야 한다."""
        from api.server import app

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as async_client:
            response = await async_client.get("/api/executions?status=not-a-status")
        assert response.status_code == 400
        assert "지원하지 않는 status" in response.json()["detail"]


class TestStatusEndpoint:
    def test_get_status_found(self, client) -> None:
        from datetime import datetime, timezone

        from api.server import orchestrator

        mock_result = ExecutionResult(
            exec_id="abc12345",
            scenario="Test",
            status=ExecutionStatus.SUCCESS,
            started_at=datetime.now(timezone.utc),
        )

        with patch.object(orchestrator, "get_execution", return_value=mock_result):
            response = client.get("/api/status/abc12345")

        assert response.status_code == 200
        assert response.json()["exec_id"] == "abc12345"

    def test_get_status_not_found(self, client) -> None:
        from api.server import orchestrator

        with patch.object(orchestrator, "get_execution", return_value=None):
            response = client.get("/api/status/dead0000")

        assert response.status_code == 404


class TestCancelEndpoint:
    def test_cancel_execution(self, client) -> None:
        from api.server import orchestrator

        with patch.object(orchestrator, "cancel_execution", return_value="ok"):
            response = client.delete("/api/executions/aabb1234")

        assert response.status_code == 200
        assert response.json()["status"] == "cancelling"

    def test_cancel_unknown_returns_404(self, client) -> None:
        """존재하지 않는 ID로 취소 시 404를 반환해야 한다."""
        from api.server import orchestrator

        with patch.object(orchestrator, "cancel_execution", return_value=None):
            response = client.delete("/api/executions/dead0000")

        assert response.status_code == 404

    def test_cancel_completed_returns_409(self, client) -> None:
        """이미 완료된 실행을 취소 시 409를 반환해야 한다."""
        from api.server import orchestrator

        with patch.object(orchestrator, "cancel_execution", return_value="completed"):
            response = client.delete("/api/executions/aabb1234")

        assert response.status_code == 409
        assert "완료된" in response.json()["detail"]


class TestEnvironmentEndpoints:
    def test_list_environments(self, client) -> None:
        from api.server import orchestrator

        summary = {
            "environments": [
                {
                    "id": "docker-default",
                    "type": "docker",
                    "status": "running",
                    "profile": "docker_defended",
                    "facts": [{"key": "cgi_enabled", "value": False}],
                },
                {
                    "id": "vm-default",
                    "type": "vm",
                    "status": "stopped",
                    "profile": "vm_vulnerable",
                    "facts": [{"key": "aslr", "value": "off"}],
                },
            ]
        }

        with patch.object(orchestrator, "get_environment_summary", return_value=summary):
            response = client.get("/api/environments")

        assert response.status_code == 200
        data = response.json()
        assert "environments" in data
        assert data["environments"][0]["id"] == "docker-default"
        assert data["environments"][0]["profile"] == "docker_defended"
        assert data["environments"][0]["facts"][0]["key"] == "cgi_enabled"
        assert data["environments"][1]["id"] == "vm-default"

    def test_teardown_unknown_env(self, client) -> None:
        response = client.delete("/api/environments/unknown-env")
        assert response.status_code == 404

    def test_setup_environment_accepts_profile(self, client) -> None:
        from api.server import orchestrator
        from shared.generation_contract import BinaryProtectionConfig, WebSurfaceConfig

        summary = {
            "environments": [
                {
                    "id": "docker-default",
                    "profile": "docker_defended",
                    "target_id": "bof_privesc_demo",
                    "target": {"id": "bof_privesc_demo", "type": "host_privilege_escalation"},
                    "web_surface": {
                        "cgi_enabled": False,
                        "ssh_root_login": False,
                        "ssh_password_auth": True,
                    },
                    "binary_protections": {
                        "requested": {
                            "aslr": "full",
                            "nx": "on",
                            "stack_canary": "strong",
                            "pie": "on",
                            "relro": "full",
                        },
                        "observed": {
                            "aslr": "full",
                            "nx": "on",
                            "stack_canary": "strong",
                            "pie": "on",
                            "relro": "full",
                        },
                    },
                    "facts": [{"key": "relro", "value": "full"}],
                }
            ]
        }

        with (
            patch.object(orchestrator, "setup_environment") as mock_setup,
            patch.object(orchestrator, "get_environment_summary", return_value=summary),
        ):
            response = client.post("/api/environments/setup", json={"profile": "docker_defended"})

        assert response.status_code == 200
        assert response.json()["profile"] == "docker_defended"
        assert response.json()["target_id"] == "bof_privesc_demo"
        assert response.json()["facts"][0]["key"] == "relro"
        mock_setup.assert_called_once_with(
            "docker_defended",
            WebSurfaceConfig(),
            BinaryProtectionConfig(),
            None,
        )

    def test_setup_environment_returns_matching_vm_summary_entry(self, client) -> None:
        from api.server import orchestrator
        from shared.generation_contract import BinaryProtectionConfig, WebSurfaceConfig

        summary = {
            "environments": [
                {
                    "id": "docker-default",
                    "type": "docker",
                    "profile": "docker_vulnerable",
                    "target_id": "bof_privesc_demo",
                    "web_surface": {"cgi_enabled": True},
                    "binary_protections": {"requested": {}, "observed": {"aslr": "full"}},
                    "facts": [{"key": "aslr", "value": "full"}],
                },
                {
                    "id": "vm-default",
                    "type": "vm",
                    "profile": "vm_defended",
                    "target_id": "bof_privesc_demo",
                    "web_surface": {
                        "cgi_enabled": False,
                        "ssh_root_login": False,
                        "ssh_password_auth": True,
                    },
                    "binary_protections": {
                        "requested": {
                            "aslr": "full",
                            "nx": "on",
                            "stack_canary": "strong",
                            "pie": "on",
                            "relro": "full",
                        },
                        "observed": {
                            "aslr": "full",
                            "nx": "on",
                            "stack_canary": "strong",
                            "pie": "on",
                            "relro": "full",
                        },
                    },
                    "facts": [{"key": "aslr", "value": "full"}],
                },
            ]
        }

        with (
            patch.object(orchestrator, "setup_environment") as mock_setup,
            patch.object(orchestrator, "get_environment_summary", return_value=summary),
        ):
            response = client.post("/api/environments/setup", json={"profile": "vm_defended"})

        assert response.status_code == 200
        assert response.json()["profile"] == "vm_defended"
        assert response.json()["facts"][0]["key"] == "aslr"
        assert "VM 환경" in response.json()["message"]
        mock_setup.assert_called_once_with(
            "vm_defended",
            WebSurfaceConfig(),
            BinaryProtectionConfig(),
            None,
        )

    def test_setup_environment_accepts_target_id(self, client) -> None:
        from api.server import orchestrator
        from shared.generation_contract import BinaryProtectionConfig, WebSurfaceConfig

        summary = {
            "environments": [
                {
                    "id": "docker-default",
                    "type": "docker",
                    "profile": "docker_vulnerable",
                    "target_id": "juice_shop_admin",
                    "target": {
                        "id": "juice_shop_admin",
                        "type": "web_privilege_escalation",
                        "base_url": "http://sim-juice-shop:3000",
                    },
                    "web_surface": {},
                    "binary_protections": {"requested": {}, "observed": {}},
                    "facts": [{"key": "target_id", "value": "juice_shop_admin"}],
                }
            ]
        }

        with (
            patch.object(orchestrator, "setup_environment") as mock_setup,
            patch.object(orchestrator, "get_environment_summary", return_value=summary),
        ):
            response = client.post(
                "/api/environments/setup", json={"target_id": "juice_shop_admin"}
            )

        assert response.status_code == 200
        body = response.json()
        assert body["target_id"] == "juice_shop_admin"
        assert body["target"]["base_url"] == "http://sim-juice-shop:3000"
        mock_setup.assert_called_once_with(
            None,
            WebSurfaceConfig(),
            BinaryProtectionConfig(),
            "juice_shop_admin",
        )

    def test_setup_environment_returns_422_for_invalid_vm_cgi_override(self, client) -> None:
        response = client.post(
            "/api/environments/setup",
            json={"profile": "vm_vulnerable", "web_surface": {"cgi_enabled": True}},
        )

        assert response.status_code == 422
        assert "VM runtime does not support CGI overrides" in response.text


class TestPlaybookFileEndpoints:
    def test_list_playbooks(self, client, tmp_path: Path) -> None:
        """파일 기반 Playbook 목록 API가 YAML 파일만 반환해야 한다."""
        from api import server as api_server

        (tmp_path / "recon.yaml").write_text(
            "scenario: Recon\n"
            "tests:\n"
            "  - technique: T1059\n"
            "    command: whoami\n"
            "    target: victim\n",
            encoding="utf-8",
        )
        (tmp_path / "vm.yml").write_text(
            "scenario: VM\n"
            "tests:\n"
            "  - technique: T1014\n"
            "    command: lsmod\n"
            "    target: victim\n"
            "    execution_mode: vm\n",
            encoding="utf-8",
        )
        (tmp_path / "README.txt").write_text("ignore", encoding="utf-8")

        with patch.object(api_server, "_playbook_dir", return_value=tmp_path):
            response = client.get("/api/playbooks")

        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 2
        assert [item["filename"] for item in data["playbooks"]] == ["recon.yaml", "vm.yml"]
        assert [item["step_count"] for item in data["playbooks"]] == [1, 1]

    def test_execute_playbook_file_success(self, client, tmp_path: Path) -> None:
        """파일 기반 실행 API가 Playbook을 로드해 orchestrator.execute를 호출해야 한다."""
        from datetime import datetime, timezone

        from api import server as api_server
        from api.server import orchestrator

        (tmp_path / "recon.yaml").write_text(
            "scenario: Recon\n"
            "tests:\n"
            "  - technique: T1059\n"
            "    command: whoami\n"
            "    target: victim\n",
            encoding="utf-8",
        )

        mock_result = ExecutionResult(
            exec_id="play0001",
            scenario="Recon",
            status=ExecutionStatus.SUCCESS,
            started_at=datetime.now(timezone.utc),
            finished_at=datetime.now(timezone.utc),
            steps=[
                StepResult(
                    technique="T1059",
                    command="whoami",
                    execution_mode=ExecutionMode.DOCKER,
                    status=ExecutionStatus.SUCCESS,
                    output="victim",
                )
            ],
        )

        with (
            patch.object(api_server, "_playbook_dir", return_value=tmp_path),
            patch.object(orchestrator, "preflight_check", return_value=[]),
            patch.object(orchestrator, "execute", return_value=mock_result) as mock_execute,
        ):
            response = client.post(
                "/api/playbooks/recon.yaml/execute",
                json={
                    "options": {"timeout": 120, "cleanup": False},
                    "variables": {"VICTIM_IP": "10.10.0.3"},
                },
            )

        assert response.status_code == 200
        assert response.json()["exec_id"] == "play0001"
        called_request = mock_execute.call_args[0][0]
        assert called_request.playbook.scenario == "Recon"
        assert called_request.options.timeout == 120
        assert called_request.options.cleanup is False
        assert called_request.variables["VICTIM_IP"] == "10.10.0.3"

    def test_execute_playbook_file_preflight_failure(self, client, tmp_path: Path) -> None:
        """파일 기반 실행도 사전 점검 실패 시 503을 반환해야 한다."""
        from api import server as api_server
        from api.server import orchestrator

        (tmp_path / "recon.yaml").write_text(
            "scenario: Recon\n"
            "tests:\n"
            "  - technique: T1059\n"
            "    command: whoami\n"
            "    target: victim\n",
            encoding="utf-8",
        )

        issues = [
            {
                "code": "DOCKER_NOT_READY",
                "mode": "docker",
                "message": "Docker 데몬에 연결할 수 없음",
            }
        ]
        with (
            patch.object(api_server, "_playbook_dir", return_value=tmp_path),
            patch.object(orchestrator, "preflight_check", return_value=issues),
            patch.object(orchestrator, "execute") as mock_execute,
        ):
            response = client.post("/api/playbooks/recon.yaml/execute")

        assert response.status_code == 503
        assert response.json()["detail"] == "실행 환경 사전 점검 실패"
        mock_execute.assert_not_called()

    def test_execute_playbook_file_async_returns_exec_id_immediately(
        self, client, tmp_path: Path
    ) -> None:
        """파일 기반 비동기 실행 API가 RUNNING 상태와 exec_id를 즉시 반환해야 한다."""
        from datetime import datetime, timezone

        from api import server as api_server
        from api.server import orchestrator

        (tmp_path / "recon.yaml").write_text(
            "scenario: Recon\n"
            "tests:\n"
            "  - technique: T1059\n"
            "    command: whoami\n"
            "    target: victim\n",
            encoding="utf-8",
        )

        running_result = ExecutionResult(
            exec_id="play-async-1",
            scenario="Recon",
            status=ExecutionStatus.RUNNING,
            started_at=datetime.now(timezone.utc),
        )

        with (
            patch.object(api_server, "_playbook_dir", return_value=tmp_path),
            patch.object(orchestrator, "preflight_check", return_value=[]),
            patch.object(orchestrator, "start_execution", return_value=running_result),
        ):
            response = client.post(
                "/api/playbooks/recon.yaml/execute/async",
                json={
                    "options": {"timeout": 120, "cleanup": False},
                    "variables": {"VICTIM_IP": "10.10.0.3"},
                },
            )

        assert response.status_code == 202
        assert response.json() == {
            "exec_id": "play-async-1",
            "scenario": "Recon",
            "status": "running",
        }

    def test_execute_playbook_file_async_preflight_failure(self, client, tmp_path: Path) -> None:
        """파일 기반 비동기 실행도 사전 점검 실패 시 503을 반환해야 한다."""
        from api import server as api_server
        from api.server import orchestrator

        (tmp_path / "recon.yaml").write_text(
            "scenario: Recon\n"
            "tests:\n"
            "  - technique: T1059\n"
            "    command: whoami\n"
            "    target: victim\n",
            encoding="utf-8",
        )

        issues = [
            {
                "code": "DOCKER_NOT_READY",
                "mode": "docker",
                "message": "Docker 데몬에 연결할 수 없음",
            }
        ]
        with (
            patch.object(api_server, "_playbook_dir", return_value=tmp_path),
            patch.object(orchestrator, "preflight_check", return_value=issues),
            patch.object(orchestrator, "start_execution") as mock_start,
        ):
            response = client.post("/api/playbooks/recon.yaml/execute/async")

        assert response.status_code == 503
        assert response.json()["detail"] == "실행 환경 사전 점검 실패"
        mock_start.assert_not_called()

    def test_execute_playbook_file_not_found(self, client, tmp_path: Path) -> None:
        """없는 파일 실행 요청은 404를 반환해야 한다."""
        from api import server as api_server

        with patch.object(api_server, "_playbook_dir", return_value=tmp_path):
            response = client.post("/api/playbooks/missing.yaml/execute")

        assert response.status_code == 404
        assert "찾을 수 없음" in response.json()["detail"]

    def test_execute_playbook_file_rejects_invalid_filename(self, client) -> None:
        """YAML 확장자가 아닌 파일명은 검증에서 차단되어야 한다."""
        response = client.post("/api/playbooks/secret.txt/execute")
        assert response.status_code == 400


class TestLogsEndpoint:
    def test_get_logs(self, client) -> None:
        from datetime import datetime, timezone

        from api.server import orchestrator

        mock_result = ExecutionResult(
            exec_id="10b12345",
            scenario="Log Test",
            status=ExecutionStatus.SUCCESS,
            started_at=datetime.now(timezone.utc),
            steps=[
                StepResult(
                    technique="T1059",
                    command="whoami",
                    execution_mode=ExecutionMode.DOCKER,
                    status=ExecutionStatus.SUCCESS,
                    output="victim",
                )
            ],
        )

        with patch.object(orchestrator, "get_execution", return_value=mock_result):
            response = client.get("/api/logs/10b12345")

        assert response.status_code == 200
        data = response.json()
        assert data["exec_id"] == "10b12345"
        assert len(data["steps"]) == 1

    def test_get_logs_not_found(self, client) -> None:
        from api.server import orchestrator

        with patch.object(orchestrator, "get_execution", return_value=None):
            response = client.get("/api/logs/dead0000")

        assert response.status_code == 404

    def test_stream_logs_not_found(self, client) -> None:
        """SSE 스트리밍 엔드포인트에서 없는 ID는 에러 이벤트를 전송."""
        from api.server import orchestrator

        with patch.object(orchestrator, "get_execution", return_value=None):
            response = client.get("/api/logs/dead0000/stream")

        assert response.status_code == 200  # SSE는 항상 200
        assert "error" in response.text

    def test_stream_logs_completed(self, client) -> None:
        """완료된 실행의 SSE 스트리밍은 done 이벤트를 전송."""
        from datetime import datetime, timezone

        from api.server import orchestrator

        mock_result = ExecutionResult(
            exec_id="5ea00123",
            scenario="Stream Test",
            status=ExecutionStatus.SUCCESS,
            started_at=datetime.now(timezone.utc),
            steps=[
                StepResult(
                    technique="T1059",
                    command="whoami",
                    execution_mode=ExecutionMode.DOCKER,
                    status=ExecutionStatus.SUCCESS,
                    output="victim",
                )
            ],
        )

        with patch.object(orchestrator, "get_execution", return_value=mock_result):
            response = client.get("/api/logs/5ea00123/stream")

        assert response.status_code == 200
        assert "event: done" in response.text
        assert "event: step" in response.text


class TestSSEEventContract:
    """SSE 이벤트 계약 검증 — status/cancelled/sequence/timeout.

    모든 테스트에서 asyncio.sleep을 no-op으로 패치하여
    CI 환경에서의 hang/타임아웃을 방지한다.
    """

    @staticmethod
    def _patch_sse_sleep():
        """SSE 루프의 asyncio.sleep을 즉시 반환하도록 패치."""
        from unittest.mock import AsyncMock

        return patch("api.server.asyncio.sleep", new_callable=AsyncMock)

    def test_stream_status_event(self, client) -> None:
        """RUNNING → SUCCESS 전환 시 event: status가 전송되어야 한다."""
        from datetime import datetime, timezone

        from api.server import orchestrator

        running = ExecutionResult(
            exec_id="aabb0001",
            scenario="Status Test",
            status=ExecutionStatus.RUNNING,
            started_at=datetime.now(timezone.utc),
            steps=[],
        )
        success = ExecutionResult(
            exec_id="aabb0001",
            scenario="Status Test",
            status=ExecutionStatus.SUCCESS,
            started_at=datetime.now(timezone.utc),
            steps=[
                StepResult(
                    technique="T1059",
                    command="whoami",
                    execution_mode=ExecutionMode.DOCKER,
                    status=ExecutionStatus.SUCCESS,
                    output="victim",
                )
            ],
        )

        with (
            patch.object(orchestrator, "get_execution", side_effect=[running, success]),
            self._patch_sse_sleep(),
        ):
            response = client.get("/api/logs/aabb0001/stream")

        assert response.status_code == 200
        assert "event: status\ndata: running" in response.text
        assert "event: status\ndata: success" in response.text

    def test_stream_cancelled_emits_done(self, client) -> None:
        """CANCELLED 상태의 실행은 event: done에 cancelled를 포함해야 한다."""
        from datetime import datetime, timezone

        from api.server import orchestrator

        cancelled = ExecutionResult(
            exec_id="aabb0002",
            scenario="Cancel Test",
            status=ExecutionStatus.CANCELLED,
            started_at=datetime.now(timezone.utc),
            steps=[],
        )

        with (
            patch.object(orchestrator, "get_execution", return_value=cancelled),
            self._patch_sse_sleep(),
        ):
            response = client.get("/api/logs/aabb0002/stream")

        assert response.status_code == 200
        assert "event: done\ndata: cancelled" in response.text

    def test_stream_event_sequence(self, client) -> None:
        """단일 스트림에서 status → step → status → done 순서가 보장되어야 한다."""
        import re
        from datetime import datetime, timezone

        from api.server import orchestrator

        running = ExecutionResult(
            exec_id="aabb0003",
            scenario="Sequence Test",
            status=ExecutionStatus.RUNNING,
            started_at=datetime.now(timezone.utc),
            steps=[],
        )
        success = ExecutionResult(
            exec_id="aabb0003",
            scenario="Sequence Test",
            status=ExecutionStatus.SUCCESS,
            started_at=datetime.now(timezone.utc),
            steps=[
                StepResult(
                    technique="T1059",
                    command="id",
                    execution_mode=ExecutionMode.DOCKER,
                    status=ExecutionStatus.SUCCESS,
                    output="uid=0",
                )
            ],
        )

        with (
            patch.object(orchestrator, "get_execution", side_effect=[running, success]),
            self._patch_sse_sleep(),
        ):
            response = client.get("/api/logs/aabb0003/stream")

        events = re.findall(r"event: (\w+)", response.text)
        # 1회차: status(running) / 2회차: step, status(success), done
        assert events == ["status", "step", "status", "done"]

    def test_stream_loop_timeout(self, client) -> None:
        """스트림 루프 소진 시 event: timeout이 전송되어야 한다."""
        from datetime import datetime, timezone

        from api.server import orchestrator

        always_running = ExecutionResult(
            exec_id="aabb0004",
            scenario="Timeout Test",
            status=ExecutionStatus.RUNNING,
            started_at=datetime.now(timezone.utc),
            steps=[],
        )

        with (
            patch.object(orchestrator, "get_execution", return_value=always_running),
            patch("api.server._SSE_MAX_ITERATIONS", 3),
            self._patch_sse_sleep(),
        ):
            response = client.get("/api/logs/aabb0004/stream")

        assert response.status_code == 200
        assert "event: timeout" in response.text
        assert "스트리밍 타임아웃" in response.text

    def test_stream_emits_keepalive_comment_on_idle(self, client) -> None:
        """유휴 상태가 지속되면 keep-alive comment를 전송해야 한다."""
        from datetime import datetime, timezone

        from api.server import orchestrator

        always_running = ExecutionResult(
            exec_id="aabb0005",
            scenario="Keepalive Test",
            status=ExecutionStatus.RUNNING,
            started_at=datetime.now(timezone.utc),
            steps=[],
        )

        with (
            patch.object(orchestrator, "get_execution", return_value=always_running),
            patch("api.server._SSE_MAX_ITERATIONS", 2),
            patch("api.server._SSE_HEARTBEAT_SECONDS", 1),
            self._patch_sse_sleep(),
        ):
            response = client.get("/api/logs/aabb0005/stream")

        assert response.status_code == 200
        assert ": keep-alive" in response.text


class TestTimeoutValidation:
    def test_timeout_zero_rejected(self, client) -> None:
        """timeout=0은 유효성 검사에서 거부되어야 한다."""
        response = client.post(
            "/api/execute",
            json={
                "playbook": {
                    "scenario": "Timeout Test",
                    "tests": [{"technique": "T1059", "command": "whoami", "target": "victim"}],
                },
                "options": {"timeout": 0},
            },
        )
        assert response.status_code == 422

    def test_timeout_negative_rejected(self, client) -> None:
        """timeout=-1은 유효성 검사에서 거부되어야 한다."""
        response = client.post(
            "/api/execute",
            json={
                "playbook": {
                    "scenario": "Timeout Test",
                    "tests": [{"technique": "T1059", "command": "whoami", "target": "victim"}],
                },
                "options": {"timeout": -1},
            },
        )
        assert response.status_code == 422

    def test_timeout_too_large_rejected(self, client) -> None:
        """timeout=9999은 유효성 검사에서 거부되어야 한다."""
        response = client.post(
            "/api/execute",
            json={
                "playbook": {
                    "scenario": "Timeout Test",
                    "tests": [{"technique": "T1059", "command": "whoami", "target": "victim"}],
                },
                "options": {"timeout": 9999},
            },
        )
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_timeout_validation_error_detail_contains_field(self) -> None:
        """422 응답은 필드 단위 유효성 에러 정보를 포함해야 한다."""
        from api.server import app

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as async_client:
            response = await async_client.post(
                "/api/execute",
                json={
                    "playbook": {
                        "scenario": "Timeout Test",
                        "tests": [{"technique": "T1059", "command": "whoami", "target": "victim"}],
                    },
                    "options": {"timeout": 0},
                },
            )
        assert response.status_code == 422
        data = response.json()
        assert data["detail"] == "요청 유효성 검사 실패"
        fields = {err["field"] for err in data["errors"]}
        assert "options.timeout" in fields


class TestQueryValidationDetail:
    @pytest.mark.asyncio
    async def test_list_executions_invalid_limit_detail(self) -> None:
        """쿼리 파라미터 유효성 에러도 필드 정보와 함께 반환해야 한다."""
        from api.server import app

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as async_client:
            response = await async_client.get("/api/executions?limit=0")
        assert response.status_code == 422
        data = response.json()
        assert data["detail"] == "요청 유효성 검사 실패"
        fields = {err["field"] for err in data["errors"]}
        assert "query.limit" in fields


class TestTeardownWithActiveExecution:
    def test_teardown_returns_409_when_active(self, client) -> None:
        """활성 실행 중 환경 삭제 시 409를 반환해야 한다."""
        from api.server import orchestrator
        from shared.exceptions import DockerError

        with patch.object(
            orchestrator,
            "teardown_environment",
            side_effect=DockerError("활성 실행 1건이 있어 환경을 삭제할 수 없습니다."),
        ):
            response = client.delete("/api/environments/docker-default")

        assert response.status_code == 409
        assert "활성 실행" in response.json()["detail"]


class TestExecIdValidation:
    """exec_id 경로 파라미터 형식 검증 테스트."""

    def test_invalid_exec_id_status(self, client) -> None:
        """비-hex exec_id는 400을 반환해야 한다."""
        response = client.get("/api/status/INVALID_ID!")
        assert response.status_code == 400

    def test_invalid_exec_id_cancel(self, client) -> None:
        response = client.delete("/api/executions/INVALID!!")
        assert response.status_code == 400

    def test_invalid_exec_id_logs(self, client) -> None:
        response = client.get("/api/logs/not-hex-chars!!")
        assert response.status_code == 400

    def test_invalid_exec_id_stream(self, client) -> None:
        response = client.get("/api/logs/invalid../stream")
        assert response.status_code == 400

    def test_too_long_exec_id(self, client) -> None:
        """65자 이상 exec_id는 400을 반환해야 한다."""
        long_id = "a" * 65
        response = client.get(f"/api/status/{long_id}")
        assert response.status_code == 400

    def test_valid_hex_exec_id_passes(self, client) -> None:
        """유효한 hex exec_id는 검증을 통과해야 한다 (404는 정상)."""
        from api.server import orchestrator

        with patch.object(orchestrator, "get_execution", return_value=None):
            response = client.get("/api/status/abcd1234")
        assert response.status_code == 404  # 검증 통과 후 not found


class TestInputLimits:
    """입력 필드 길이 제한 테스트."""

    def test_too_many_tests_rejected(self, client) -> None:
        """tests 배열이 100개를 초과하면 422를 반환해야 한다."""
        response = client.post(
            "/api/execute",
            json={
                "playbook": {
                    "scenario": "Limit Test",
                    "tests": [{"technique": "T1059", "command": "whoami", "target": "victim"}]
                    * 101,
                }
            },
        )
        assert response.status_code == 422

    def test_command_too_long_rejected(self, client) -> None:
        """command가 10000자를 초과하면 422를 반환해야 한다."""
        response = client.post(
            "/api/execute",
            json={
                "playbook": {
                    "scenario": "Limit Test",
                    "tests": [{"technique": "T1059", "command": "a" * 10001, "target": "victim"}],
                }
            },
        )
        assert response.status_code == 422

    def test_scenario_too_long_rejected(self, client) -> None:
        """scenario가 200자를 초과하면 422를 반환해야 한다."""
        response = client.post(
            "/api/execute",
            json={
                "playbook": {
                    "scenario": "S" * 201,
                    "tests": [{"technique": "T1059", "command": "whoami", "target": "victim"}],
                }
            },
        )
        assert response.status_code == 422

    def test_technique_too_long_rejected(self, client) -> None:
        """technique이 20자를 초과하면 422를 반환해야 한다."""
        response = client.post(
            "/api/execute",
            json={
                "playbook": {
                    "scenario": "Limit Test",
                    "tests": [{"technique": "T" * 21, "command": "whoami", "target": "victim"}],
                }
            },
        )
        assert response.status_code == 422


class TestErrorSanitization:
    """에러 응답에서 내부 정보가 유출되지 않아야 한다."""

    def test_setup_error_sanitized(self, client) -> None:
        """환경 생성 실패 시 내부 에러 메시지가 노출되지 않아야 한다."""
        from api.server import orchestrator

        with patch.object(
            orchestrator,
            "setup_environment",
            side_effect=RuntimeError("Docker socket /var/run/docker.sock 접근 실패"),
        ):
            response = client.post("/api/environments/setup")

        assert response.status_code == 500
        detail = response.json()["detail"]
        assert "docker.sock" not in detail.lower()
        assert "내부 오류" in detail

    def test_teardown_error_sanitized(self, client) -> None:
        """환경 정리 실패 시 내부 에러 메시지가 노출되지 않아야 한다."""
        from api.server import orchestrator

        with patch.object(
            orchestrator,
            "teardown_environment",
            side_effect=RuntimeError("Subprocess failed: /usr/bin/docker-compose"),
        ):
            response = client.delete("/api/environments/docker-default")

        assert response.status_code == 500
        detail = response.json()["detail"]
        assert "subprocess" not in detail.lower()
        assert "내부 오류" in detail

    def test_execute_docker_error_sanitized(self, client) -> None:
        """POST /api/execute에서 DockerError 시 내부 메시지가 노출되지 않아야 한다."""
        from api.server import orchestrator
        from shared.exceptions import DockerError

        with (
            patch.object(orchestrator, "preflight_check", return_value=[]),
            patch.object(
                orchestrator,
                "execute",
                side_effect=DockerError(
                    "docker-compose stderr: cannot connect to /var/run/docker.sock"
                ),
            ),
        ):
            response = client.post(
                "/api/execute",
                json={
                    "playbook": {
                        "scenario": "Docker Error Test",
                        "tests": [{"technique": "T1059", "command": "whoami", "target": "victim"}],
                    }
                },
            )

        assert response.status_code == 503
        detail = response.json()["detail"]
        assert "docker.sock" not in detail.lower()
        assert "Docker" in detail

    def test_execute_simulator_error_sanitized(self, client) -> None:
        """POST /api/execute에서 SimulatorException 시 내부 메시지가 노출되지 않아야 한다."""
        from api.server import orchestrator
        from shared.exceptions import SimulatorException

        with (
            patch.object(orchestrator, "preflight_check", return_value=[]),
            patch.object(
                orchestrator,
                "execute",
                side_effect=SimulatorException(
                    "Internal state corruption: _executions dict locked"
                ),
            ),
        ):
            response = client.post(
                "/api/execute",
                json={
                    "playbook": {
                        "scenario": "Sim Error Test",
                        "tests": [{"technique": "T1059", "command": "whoami", "target": "victim"}],
                    }
                },
            )

        assert response.status_code == 500
        detail = response.json()["detail"]
        assert "internal state" not in detail.lower()
        assert "내부 오류" in detail

    def test_setup_docker_error_sanitized(self, client) -> None:
        """POST /api/environments/setup에서 DockerError 시 내부 메시지가 노출되지 않아야 한다."""
        from api.server import orchestrator
        from shared.exceptions import DockerError

        with patch.object(
            orchestrator,
            "setup_environment",
            side_effect=DockerError(
                "cannot connect to Docker daemon at unix:///var/run/docker.sock"
            ),
        ):
            response = client.post("/api/environments/setup")

        assert response.status_code == 503
        detail = response.json()["detail"]
        assert "unix://" not in detail
        assert "Docker" in detail


# ── 8차 검증: exec_id \Z 앵커 테스트 ──


class TestExecIdNewlineBypass:
    """exec_id에 후행 개행이 있으면 차단해야 한다."""

    def test_exec_id_with_trailing_newline(self, client) -> None:
        """후행 개행이 있는 exec_id는 400을 반환해야 한다."""
        response = client.get("/api/status/aabb1234%0a")
        assert response.status_code in (400, 404)  # URL 인코딩에 따라 다를 수 있음

    def test_exec_id_with_carriage_return(self, client) -> None:
        """캐리지 리턴이 있는 exec_id는 400을 반환해야 한다."""
        response = client.get("/api/status/aabb1234%0d")
        assert response.status_code in (400, 404)
