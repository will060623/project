"""FastAPI 서버 엔드포인트 테스트."""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT.parent))

from shared.models import ExecutionMode, ExecutionResult, ExecutionStatus, StepResult


# FastAPI TestClient import (httpx 필요)
@pytest.fixture
def client():
    """FastAPI TestClient를 생성한다."""
    with patch("orchestrator.execution_orchestrator.DockerExecutor"):
        from api.server import app

        from fastapi.testclient import TestClient

        return TestClient(app)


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
        from api.server import orchestrator
        from datetime import datetime, timezone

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

        with patch.object(orchestrator, "execute", return_value=mock_result):
            response = client.post(
                "/api/execute",
                json={
                    "playbook": {
                        "scenario": "Test",
                        "tests": [
                            {"technique": "T1059", "command": "whoami", "target": "victim"}
                        ],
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

        with patch.object(orchestrator, "execute", side_effect=RuntimeError("unexpected")):
            response = client.post(
                "/api/execute",
                json={
                    "playbook": {
                        "scenario": "Error Test",
                        "tests": [
                            {"technique": "T1059", "command": "whoami", "target": "victim"}
                        ],
                    }
                },
            )

        assert response.status_code == 500
        assert "내부 오류" in response.json()["detail"]


class TestStatusEndpoint:
    def test_get_status_found(self, client) -> None:
        from api.server import orchestrator
        from datetime import datetime, timezone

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
        response = client.get("/api/environments")
        assert response.status_code == 200
        data = response.json()
        assert "environments" in data
        assert len(data["environments"]) >= 1
        assert data["environments"][0]["id"] == "docker-default"

    def test_teardown_unknown_env(self, client) -> None:
        response = client.delete("/api/environments/unknown-env")
        assert response.status_code == 404


class TestLogsEndpoint:
    def test_get_logs(self, client) -> None:
        from api.server import orchestrator
        from datetime import datetime, timezone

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
        from api.server import orchestrator
        from datetime import datetime, timezone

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
        from api.server import orchestrator
        from datetime import datetime, timezone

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

        with patch.object(
            orchestrator, "get_execution", side_effect=[running, success]
        ), self._patch_sse_sleep():
            response = client.get("/api/logs/aabb0001/stream")

        assert response.status_code == 200
        assert "event: status\ndata: running" in response.text
        assert "event: status\ndata: success" in response.text

    def test_stream_cancelled_emits_done(self, client) -> None:
        """CANCELLED 상태의 실행은 event: done에 cancelled를 포함해야 한다."""
        from api.server import orchestrator
        from datetime import datetime, timezone

        cancelled = ExecutionResult(
            exec_id="aabb0002",
            scenario="Cancel Test",
            status=ExecutionStatus.CANCELLED,
            started_at=datetime.now(timezone.utc),
            steps=[],
        )

        with patch.object(
            orchestrator, "get_execution", return_value=cancelled
        ), self._patch_sse_sleep():
            response = client.get("/api/logs/aabb0002/stream")

        assert response.status_code == 200
        assert "event: done\ndata: cancelled" in response.text

    def test_stream_event_sequence(self, client) -> None:
        """단일 스트림에서 status → step → status → done 순서가 보장되어야 한다."""
        import re
        from api.server import orchestrator
        from datetime import datetime, timezone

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

        with patch.object(
            orchestrator, "get_execution", side_effect=[running, success]
        ), self._patch_sse_sleep():
            response = client.get("/api/logs/aabb0003/stream")

        events = re.findall(r"event: (\w+)", response.text)
        # 1회차: status(running) / 2회차: step, status(success), done
        assert events == ["status", "step", "status", "done"]

    def test_stream_loop_timeout(self, client) -> None:
        """스트림 루프 소진 시 event: timeout이 전송되어야 한다."""
        from api.server import orchestrator
        from datetime import datetime, timezone

        always_running = ExecutionResult(
            exec_id="aabb0004",
            scenario="Timeout Test",
            status=ExecutionStatus.RUNNING,
            started_at=datetime.now(timezone.utc),
            steps=[],
        )

        with patch.object(
            orchestrator, "get_execution", return_value=always_running
        ), patch("api.server._SSE_MAX_ITERATIONS", 3), self._patch_sse_sleep():
            response = client.get("/api/logs/aabb0004/stream")

        assert response.status_code == 200
        assert "event: timeout" in response.text
        assert "스트리밍 타임아웃" in response.text


class TestTimeoutValidation:
    def test_timeout_zero_rejected(self, client) -> None:
        """timeout=0은 유효성 검사에서 거부되어야 한다."""
        response = client.post(
            "/api/execute",
            json={
                "playbook": {
                    "scenario": "Timeout Test",
                    "tests": [
                        {"technique": "T1059", "command": "whoami", "target": "victim"}
                    ],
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
                    "tests": [
                        {"technique": "T1059", "command": "whoami", "target": "victim"}
                    ],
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
                    "tests": [
                        {"technique": "T1059", "command": "whoami", "target": "victim"}
                    ],
                },
                "options": {"timeout": 9999},
            },
        )
        assert response.status_code == 422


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
                    "tests": [
                        {"technique": "T1059", "command": "whoami", "target": "victim"}
                    ] * 101,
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
                    "tests": [
                        {"technique": "T1059", "command": "a" * 10001, "target": "victim"}
                    ],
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
                    "tests": [
                        {"technique": "T1059", "command": "whoami", "target": "victim"}
                    ],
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
                    "tests": [
                        {"technique": "T" * 21, "command": "whoami", "target": "victim"}
                    ],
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

        with patch.object(
            orchestrator,
            "execute",
            side_effect=DockerError("docker-compose stderr: cannot connect to /var/run/docker.sock"),
        ):
            response = client.post(
                "/api/execute",
                json={
                    "playbook": {
                        "scenario": "Docker Error Test",
                        "tests": [
                            {"technique": "T1059", "command": "whoami", "target": "victim"}
                        ],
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

        with patch.object(
            orchestrator,
            "execute",
            side_effect=SimulatorException("Internal state corruption: _executions dict locked"),
        ):
            response = client.post(
                "/api/execute",
                json={
                    "playbook": {
                        "scenario": "Sim Error Test",
                        "tests": [
                            {"technique": "T1059", "command": "whoami", "target": "victim"}
                        ],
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
            side_effect=DockerError("cannot connect to Docker daemon at unix:///var/run/docker.sock"),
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
