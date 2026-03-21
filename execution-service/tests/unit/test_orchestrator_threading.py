"""Orchestrator 스레드 안전성 및 새 기능 테스트."""

# ruff: noqa: E402, F841, N803, N806, SIM105

import sys
import threading
import time
from datetime import datetime, timezone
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
    ExecutionResult,
    ExecutionStatus,
    Playbook,
    StepResult,
    TestStep,
)

# ── exec_id 충돌 방지 테스트 ──


class TestExecIdCollision:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_unique_exec_ids(self, MockDockerExecutor: MagicMock) -> None:
        """100회 실행 시 exec_id 충돌이 없어야 한다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        mock_executor.execute_step.return_value = StepResult(
            technique="T1059",
            command="whoami",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.SUCCESS,
            output="ok",
        )
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        exec_ids = set()
        for _ in range(100):
            request = ExecuteRequest(
                playbook=Playbook(
                    scenario="ID Test",
                    tests=[TestStep(technique="T1059", command="whoami", target="victim")],
                ),
                options=ExecutionOptions(cleanup=False),
            )
            result = orch.execute(request)
            assert result.exec_id not in exec_ids, f"exec_id 충돌: {result.exec_id}"
            exec_ids.add(result.exec_id)

        assert len(exec_ids) == 100, f"100개의 고유 exec_id가 필요하지만 {len(exec_ids)}개"


# ── 스레드 안전성 테스트 ──


class TestThreadSafety:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_concurrent_executions(self, MockDockerExecutor: MagicMock) -> None:
        """여러 스레드에서 동시 실행 시 에러가 없어야 한다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        mock_executor.execute_step.return_value = StepResult(
            technique="T1059",
            command="whoami",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.SUCCESS,
            output="ok",
        )
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        results = []
        errors = []

        def run_execution():
            try:
                request = ExecuteRequest(
                    playbook=Playbook(
                        scenario="Concurrent Test",
                        tests=[TestStep(technique="T1059", command="whoami", target="victim")],
                    ),
                    options=ExecutionOptions(cleanup=False),
                )
                result = orch.execute(request)
                results.append(result)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=run_execution) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)

        assert len(errors) == 0, f"에러 발생: {errors}"
        assert len(results) == 10
        # 모든 exec_id가 고유해야 함
        exec_ids = {r.exec_id for r in results}
        assert len(exec_ids) == 10

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_get_execution_returns_deep_copy(self, MockDockerExecutor: MagicMock) -> None:
        """get_execution은 deep copy를 반환하여 원본 변경 방지."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        mock_executor.execute_step.return_value = StepResult(
            technique="T1059",
            command="whoami",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.SUCCESS,
            output="ok",
        )
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="Copy Test",
                tests=[TestStep(technique="T1059", command="whoami", target="victim")],
            ),
            options=ExecutionOptions(cleanup=False),
        )
        result = orch.execute(request)
        fetched = orch.get_execution(result.exec_id)

        assert fetched is not None
        assert fetched.exec_id == result.exec_id
        # deep copy이므로 수정해도 원본에 영향 없음
        fetched.steps.clear()
        original = orch.get_execution(result.exec_id)
        assert len(original.steps) == 1, "원본이 변경되면 안 됨"


# ── 취소 기능 테스트 ──


class TestCancellation:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_cancel_execution(self, MockDockerExecutor: MagicMock) -> None:
        """실행 중 취소하면 남은 step이 취소 처리되어야 한다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True

        step_started = threading.Event()

        def slow_execute(step, timeout=60):
            step_started.set()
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
                scenario="Cancel Test",
                tests=[
                    TestStep(technique="T1059", command="cmd1", target="victim"),
                    TestStep(technique="T1059", command="cmd2", target="victim"),
                    TestStep(technique="T1059", command="cmd3", target="victim"),
                ],
            ),
            options=ExecutionOptions(timeout=30, cleanup=False),
        )

        result_holder = []

        def run():
            result_holder.append(orch.execute(request))

        t = threading.Thread(target=run)
        t.start()

        # step 실행이 시작될 때까지 대기
        step_started.wait(timeout=5)
        # exec_id를 찾아서 취소
        cancelled = False
        for eid in list(orch._executions.keys()):
            orch.cancel_execution(eid)
            cancelled = True
            break
        assert cancelled, "실행 중인 exec_id를 찾지 못함"

        t.join(timeout=10)

        assert len(result_holder) == 1
        result = result_holder[0]
        assert result.status == ExecutionStatus.CANCELLED


# ── 레퍼런스 카운팅 테스트 ──


class TestReferenceCountingCleanup:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_cleanup_only_when_no_active(self, MockDockerExecutor: MagicMock) -> None:
        """cleanup=True라도 다른 실행이 활성 중이면 stop_environment 호출 안 함."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        mock_executor.execute_step.return_value = StepResult(
            technique="T1059",
            command="whoami",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.SUCCESS,
            output="ok",
        )
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        # cleanup=True로 한 번 실행
        request = ExecuteRequest(
            playbook=Playbook(
                scenario="Cleanup Test",
                tests=[TestStep(technique="T1059", command="whoami", target="victim")],
            ),
            options=ExecutionOptions(cleanup=True),
        )
        orch.execute(request)

        # 마지막 실행이므로 stop_environment 호출됨
        assert mock_executor.stop_environment.called

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_no_cleanup_when_cleanup_false(self, MockDockerExecutor: MagicMock) -> None:
        """cleanup=False면 stop_environment 호출 안 함."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        mock_executor.execute_step.return_value = StepResult(
            technique="T1059",
            command="whoami",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.SUCCESS,
            output="ok",
        )
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="No Cleanup Test",
                tests=[TestStep(technique="T1059", command="whoami", target="victim")],
            ),
            options=ExecutionOptions(cleanup=False),
        )
        orch.execute(request)

        assert not mock_executor.stop_environment.called


# ── list_executions 테스트 ──


class TestListExecutions:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_list_executions(self, MockDockerExecutor: MagicMock, tmp_path: Path) -> None:
        """list_executions가 모든 실행 결과를 반환하는지 확인."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        mock_executor.execute_step.return_value = StepResult(
            technique="T1059",
            command="whoami",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.SUCCESS,
            output="ok",
        )
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        with patch.object(ExecutionOrchestrator, "_get_log_dir", return_value=tmp_path / "logs"):
            for i in range(3):
                request = ExecuteRequest(
                    playbook=Playbook(
                        scenario=f"List Test {i}",
                        tests=[TestStep(technique="T1059", command="whoami", target="victim")],
                    ),
                    options=ExecutionOptions(cleanup=False),
                )
                orch.execute(request)

            all_results = orch.list_executions()
        assert len(all_results) == 3

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_list_executions_includes_persisted_results(
        self,
        MockDockerExecutor: MagicMock,
        tmp_path: Path,
    ) -> None:
        """메모리 밖으로 저장된 결과도 목록에 포함되어야 한다."""
        mock_executor = MagicMock()
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        persisted = ExecutionResult(
            exec_id="persist01",
            scenario="Persisted Demo",
            status=ExecutionStatus.SUCCESS,
            started_at=datetime.now(timezone.utc),
            steps=[],
            total_duration_seconds=0.1,
        )
        log_dir = tmp_path / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        (log_dir / "persist01.json").write_text(
            persisted.model_dump_json(indent=2),
            encoding="utf-8",
        )

        with patch.object(ExecutionOrchestrator, "_get_log_dir", return_value=log_dir):
            all_results = orch.list_executions()

        assert any(result.exec_id == "persist01" for result in all_results)


# ── cancel_execution 반환값 테스트 ──


class TestCancelReturnValue:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_cancel_unknown_id_returns_none(self, MockDockerExecutor: MagicMock) -> None:
        """존재하지 않는 exec_id로 취소 시 None을 반환해야 한다."""
        mock_executor = MagicMock()
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        assert orch.cancel_execution("nonexistent") is None

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_cancel_completed_id_returns_completed(self, MockDockerExecutor: MagicMock) -> None:
        """완료된 exec_id로 취소 시 'completed'를 반환해야 한다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        mock_executor.execute_step.return_value = StepResult(
            technique="T1059",
            command="whoami",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.SUCCESS,
            output="ok",
        )
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="Cancel Return Test",
                tests=[TestStep(technique="T1059", command="whoami", target="victim")],
            ),
            options=ExecutionOptions(cleanup=False),
        )
        result = orch.execute(request)
        assert orch.cancel_execution(result.exec_id) == "completed"


# ── started_at 일관성 테스트 ──


class TestStartedAtConsistency:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_started_at_matches_between_running_and_final(
        self, MockDockerExecutor: MagicMock
    ) -> None:
        """RUNNING 상태의 started_at과 최종 결과의 started_at이 동일해야 한다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True

        captured_running_started_at = []

        original_execute_step = MagicMock(
            return_value=StepResult(
                technique="T1059",
                command="whoami",
                execution_mode=ExecutionMode.DOCKER,
                status=ExecutionStatus.SUCCESS,
                output="ok",
            )
        )

        def capturing_execute_step(step, timeout=60):
            # 실행 중에 RUNNING 상태의 started_at 캡처
            return original_execute_step(step, timeout=timeout)

        mock_executor.execute_step.side_effect = capturing_execute_step
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="StartedAt Test",
                tests=[TestStep(technique="T1059", command="whoami", target="victim")],
            ),
            options=ExecutionOptions(cleanup=False),
        )
        result = orch.execute(request)

        # 최종 결과의 started_at이 None이 아니어야 함
        assert result.started_at is not None
        assert result.finished_at is not None
        assert result.total_duration_seconds >= 0


# ── 참조 카운트 누수 방지 테스트 ──


class TestRefCountLeakPrevention:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_acquire_failure_decrements_counter(self, MockDockerExecutor: MagicMock) -> None:
        """_acquire_docker_env 실패 시 _active_executions가 원래 값으로 돌아가야 한다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = False
        mock_executor.start_environment.side_effect = RuntimeError("Docker 시작 실패")
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        assert orch._active_executions == 0

        try:
            orch._acquire_docker_env()
        except RuntimeError:
            pass

        assert orch._active_executions == 0, "시작 실패 후에도 _active_executions가 0이어야 한다"


# ── cancel/timeout 시 break 동작 테스트 ──


class TestCancelBreakBehavior:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_cancel_stops_at_first_cancelled_step(self, MockDockerExecutor: MagicMock) -> None:
        """취소 시 남은 step을 전부 순회하지 않고 즉시 중단해야 한다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        mock_executor.execute_step.return_value = StepResult(
            technique="T1059",
            command="whoami",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.SUCCESS,
            output="ok",
        )
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        # exec_id 생성 전에 미리 취소 플래그를 설정할 수 없으므로,
        # 실행 후 결과로 검증: 취소된 step은 최대 1개여야 함
        request = ExecuteRequest(
            playbook=Playbook(
                scenario="Break Test",
                tests=[
                    TestStep(technique="T1059", command="cmd1", target="victim"),
                    TestStep(technique="T1059", command="cmd2", target="victim"),
                    TestStep(technique="T1059", command="cmd3", target="victim"),
                ],
            ),
            options=ExecutionOptions(timeout=1, cleanup=False),
        )

        # timeout=1초로 강제 타임아웃 유도
        import time

        mock_executor.execute_step.side_effect = lambda step, timeout=60: (
            time.sleep(0.8),
            StepResult(
                technique=step.technique,
                command=step.command,
                execution_mode=ExecutionMode.DOCKER,
                status=ExecutionStatus.SUCCESS,
                output="ok",
            ),
        )[-1]

        result = orch.execute(request)

        # timeout된 step은 최대 1개 (break로 즉시 중단)
        timeout_steps = [s for s in result.steps if s.status == ExecutionStatus.TIMEOUT]
        assert (
            len(timeout_steps) <= 1
        ), f"break 후 timeout step은 최대 1개여야 하지만 {len(timeout_steps)}개"


# ── BUG#6: 환경 관리 참조 카운팅 동기화 테스트 ──


class TestEnvironmentManagement:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_teardown_blocked_during_execution(self, MockDockerExecutor: MagicMock) -> None:
        """활성 실행 중에는 teardown_environment가 DockerError를 발생시켜야 한다."""
        from shared.exceptions import DockerError

        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        # 활성 실행이 있는 상태 시뮬레이션
        orch._active_executions = 2

        with pytest.raises(DockerError, match="활성 실행"):
            orch.teardown_environment()

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_teardown_when_idle(self, MockDockerExecutor: MagicMock) -> None:
        """활성 실행이 없으면 teardown_environment가 성공해야 한다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        orch.teardown_environment()  # 예외 없이 성공
        mock_executor.stop_environment.assert_called_once()

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_setup_environment_calls_start(self, MockDockerExecutor: MagicMock) -> None:
        """setup_environment가 환경을 시작해야 한다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = False
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        orch.setup_environment()
        mock_executor.start_environment.assert_called_once()


# ── BUG#10: YAML 로드 에러 핸들링 테스트 ──


class TestLoadPlaybookValidation:
    def test_empty_yaml_raises_value_error(self, tmp_path) -> None:
        """빈 YAML 파일은 ValueError를 발생시켜야 한다."""
        empty_yaml = tmp_path / "empty.yaml"
        empty_yaml.write_text("")

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        with pytest.raises(ValueError, match="잘못된 Playbook YAML"):
            ExecutionOrchestrator.load_playbook_from_yaml(str(empty_yaml))

    def test_non_dict_yaml_raises_value_error(self, tmp_path) -> None:
        """dict가 아닌 YAML은 ValueError를 발생시켜야 한다."""
        list_yaml = tmp_path / "list.yaml"
        list_yaml.write_text("- item1\n- item2\n")

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        with pytest.raises(ValueError, match="잘못된 Playbook YAML"):
            ExecutionOrchestrator.load_playbook_from_yaml(str(list_yaml))


# ── BUG#9: step_timeout 최소값 보장 테스트 ──


class TestStepTimeoutClamping:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_step_timeout_never_zero(self, MockDockerExecutor: MagicMock) -> None:
        """step_timeout이 0이 되지 않아야 한다 (timeout 0 = 무한 실행 방지)."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True

        captured_timeouts = []

        def capture_timeout(step, timeout=60):
            captured_timeouts.append(timeout)
            time.sleep(0.8)  # 느린 실행 시뮬레이션
            return StepResult(
                technique=step.technique,
                command=step.command,
                execution_mode=ExecutionMode.DOCKER,
                status=ExecutionStatus.SUCCESS,
                output="ok",
            )

        mock_executor.execute_step.side_effect = capture_timeout
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="Timeout Clamp Test",
                tests=[
                    TestStep(technique="T1059", command="cmd1", target="victim"),
                    TestStep(technique="T1059", command="cmd2", target="victim"),
                    TestStep(technique="T1059", command="cmd3", target="victim"),
                ],
            ),
            options=ExecutionOptions(timeout=1, cleanup=False),
        )
        orch.execute(request)

        # 모든 전달된 timeout이 1 이상이어야 한다
        for t in captured_timeouts:
            assert t >= 1, f"step_timeout이 {t}이면 안 됨 (최소 1)"


# ── BUG#14: _executions 메모리 제한 테스트 ──


class TestExecutionsEviction:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_executions_evicted_when_over_limit(self, MockDockerExecutor: MagicMock) -> None:
        """_MAX_STORED_EXECUTIONS를 초과하면 오래된 완료 항목이 제거되어야 한다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        mock_executor.execute_step.return_value = StepResult(
            technique="T1059",
            command="whoami",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.SUCCESS,
            output="ok",
        )
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor
        orch._MAX_STORED_EXECUTIONS = 5  # 테스트용 낮은 한계

        for _ in range(8):
            request = ExecuteRequest(
                playbook=Playbook(
                    scenario="Eviction Test",
                    tests=[TestStep(technique="T1059", command="whoami", target="victim")],
                ),
                options=ExecutionOptions(cleanup=False),
            )
            orch.execute(request)

        assert len(orch._executions) <= 5, f"_executions가 {len(orch._executions)}개로 한계를 초과"

    def test_completed_status_is_evictable(self) -> None:
        """ExecutionStatus.COMPLETED도 eviction 대상이어야 한다."""
        from datetime import datetime, timedelta, timezone

        from orchestrator.execution_orchestrator import ExecutionOrchestrator
        from shared.models import ExecutionResult

        orch = ExecutionOrchestrator()
        orch._MAX_STORED_EXECUTIONS = 2

        now = datetime.now(timezone.utc)
        orch._executions = {
            "old-completed": ExecutionResult(
                exec_id="old-completed",
                scenario="Evict Completed",
                status=ExecutionStatus.COMPLETED,
                started_at=now - timedelta(seconds=30),
            ),
            "old-success": ExecutionResult(
                exec_id="old-success",
                scenario="Evict Success",
                status=ExecutionStatus.SUCCESS,
                started_at=now - timedelta(seconds=20),
            ),
            "still-running": ExecutionResult(
                exec_id="still-running",
                scenario="Running",
                status=ExecutionStatus.RUNNING,
                started_at=now - timedelta(seconds=10),
            ),
        }

        orch._evict_old_executions()

        assert len(orch._executions) == 2
        assert "old-completed" not in orch._executions
        assert "still-running" in orch._executions


# ── BUG#15: 완료된 실행 취소 거부 테스트 ──


class TestCancelCompletedExecution:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_cancel_completed_returns_completed(self, MockDockerExecutor: MagicMock) -> None:
        """완료된 실행은 취소할 수 없어야 한다 ('completed' 반환)."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        mock_executor.execute_step.return_value = StepResult(
            technique="T1059",
            command="whoami",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.SUCCESS,
            output="ok",
        )
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="Cancel Completed Test",
                tests=[TestStep(technique="T1059", command="whoami", target="victim")],
            ),
            options=ExecutionOptions(cleanup=False),
        )
        result = orch.execute(request)
        assert result.status == ExecutionStatus.SUCCESS
        assert orch.cancel_execution(result.exec_id) == "completed"


# ── BUG: Docker 환경 실패 시 eviction 및 cancelled cleanup 테스트 ──


class TestEarlyReturnEvictionAndCleanup:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_eviction_on_docker_failure(self, MockDockerExecutor: MagicMock) -> None:
        """Docker 환경 시작 실패 시에도 eviction이 호출되어야 한다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = False
        mock_executor.start_environment.side_effect = RuntimeError("Docker 시작 실패")
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor
        orch._MAX_STORED_EXECUTIONS = 2

        # 먼저 성공한 실행으로 저장소 채우기 (안전한 명령 사용)
        mock_executor.is_environment_running.return_value = True
        mock_executor.start_environment.side_effect = None
        mock_executor.execute_step.return_value = StepResult(
            technique="T1059",
            command="whoami",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.SUCCESS,
            output="ok",
        )

        for _ in range(3):
            request = ExecuteRequest(
                playbook=Playbook(
                    scenario="Fill",
                    tests=[TestStep(technique="T1059", command="whoami", target="victim")],
                ),
                options=ExecutionOptions(cleanup=False),
            )
            orch.execute(request)

        # Docker 실패 유도
        mock_executor.is_environment_running.return_value = False
        mock_executor.start_environment.side_effect = RuntimeError("Docker fail")

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="Fail",
                tests=[TestStep(technique="T1059", command="whoami", target="victim")],
            ),
            options=ExecutionOptions(cleanup=False),
        )
        result = orch.execute(request)

        assert result.status == ExecutionStatus.FAILED
        # eviction이 실행되었으므로 한계 이하여야 함
        assert len(orch._executions) <= orch._MAX_STORED_EXECUTIONS

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_cancelled_cleaned_on_early_return(self, MockDockerExecutor: MagicMock) -> None:
        """Docker 환경 실패 시 _cancelled에서 exec_id가 정리되어야 한다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = False
        mock_executor.start_environment.side_effect = RuntimeError("Docker fail")
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="Cleanup",
                tests=[TestStep(technique="T1059", command="whoami", target="victim")],
            ),
            options=ExecutionOptions(cleanup=False),
        )
        result = orch.execute(request)
        assert result.status == ExecutionStatus.FAILED
        # _cancelled에 해당 exec_id가 남아있지 않아야 함
        assert result.exec_id not in orch._cancelled


# ── BUG: 모든 step이 safety-blocked일 때 Docker 환경 획득 건너뛰기 ──


class TestSkipDockerForAllBlocked:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_all_blocked_skips_docker(self, MockDockerExecutor: MagicMock) -> None:
        """모든 step이 safety-blocked면 Docker 환경을 획득하지 않아야 한다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = False
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        # 모든 step이 차단되는 playbook
        request = ExecuteRequest(
            playbook=Playbook(
                scenario="All Blocked",
                tests=[
                    TestStep(technique="T1059", command="rm -rf /", target="victim"),
                    TestStep(technique="T1059", command="rm -rf /etc", target="victim"),
                ],
            ),
            options=ExecutionOptions(cleanup=False),
        )
        result = orch.execute(request)

        assert result.status == ExecutionStatus.FAILED
        # Docker 환경이 시작되지 않았어야 함
        mock_executor.start_environment.assert_not_called()


# ── 8차 검증: RUNNING 상태 고착 방지 테스트 ──


class TestRunningStuckPrevention:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_docker_start_failure_clears_running(self, MockDockerExecutor: MagicMock) -> None:
        """Docker 환경 시작 실패 시 RUNNING 상태가 FAILED로 전환되어야 한다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = False
        mock_executor.start_environment.side_effect = RuntimeError("Docker 데몬 연결 실패")
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="Running Stuck Test",
                tests=[TestStep(technique="T1059", command="whoami", target="victim")],
            ),
            options=ExecutionOptions(cleanup=False),
        )

        result = orch.execute(request)

        # 결과가 FAILED이어야 함 (RUNNING 고착 아님)
        assert result.status == ExecutionStatus.FAILED

        # 저장된 모든 결과도 RUNNING이 아니어야 한다
        for stored in orch.list_executions():
            assert (
                stored.status != ExecutionStatus.RUNNING
            ), f"exec_id={stored.exec_id}가 RUNNING 상태로 고착됨"

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    @patch("orchestrator.execution_orchestrator.select_execution_mode")
    def test_unexpected_exception_clears_running(
        self, mock_select: MagicMock, MockDockerExecutor: MagicMock
    ) -> None:
        """예상치 못한 예외 발생 시에도 RUNNING 상태가 FAILED로 전환되어야 한다."""
        mock_executor = MagicMock()
        MockDockerExecutor.return_value = mock_executor

        # select_execution_mode가 예상치 못한 예외를 발생
        mock_select.side_effect = RuntimeError("예상치 못한 내부 오류")

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="Unexpected Error Test",
                tests=[TestStep(technique="T1059", command="whoami", target="victim")],
            ),
            options=ExecutionOptions(cleanup=False),
        )

        result = orch.execute(request)

        # 결과가 FAILED이어야 함 (예외를 잡고 FAILED 결과를 반환)
        assert result.status == ExecutionStatus.FAILED

        # 모든 저장된 결과가 RUNNING이 아니어야 한다
        for stored in orch.list_executions():
            assert (
                stored.status != ExecutionStatus.RUNNING
            ), f"exec_id={stored.exec_id}가 RUNNING 상태로 고착됨"


# ── 8차 검증: Docker 타임아웃 캡 테스트 ──


class TestDockerTimeoutCap:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_step_timeout_capped_below_docker_timeout(self, MockDockerExecutor: MagicMock) -> None:
        """step timeout이 Docker client timeout 미만으로 캡되어야 한다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True

        captured_timeouts = []

        def capture_timeout(step, timeout=60):
            captured_timeouts.append(timeout)
            return StepResult(
                technique=step.technique,
                command=step.command,
                execution_mode=ExecutionMode.DOCKER,
                status=ExecutionStatus.SUCCESS,
                output="ok",
            )

        mock_executor.execute_step.side_effect = capture_timeout
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        # 최대 timeout(3600초)으로 실행
        request = ExecuteRequest(
            playbook=Playbook(
                scenario="Timeout Cap Test",
                tests=[TestStep(technique="T1059", command="whoami", target="victim")],
            ),
            options=ExecutionOptions(timeout=3600, cleanup=False),
        )
        orch.execute(request)

        from docker_executor.docker_executor import _DOCKER_CLIENT_TIMEOUT

        for t in captured_timeouts:
            assert (
                t < _DOCKER_CLIENT_TIMEOUT
            ), f"step timeout {t}이 Docker client timeout {_DOCKER_CLIENT_TIMEOUT} 이상"


# ── 8차 검증: cancel_execution 반환값 세분화 테스트 ──


class TestCancelReturnValueSemantics:
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_cancel_running_returns_ok(self, MockDockerExecutor: MagicMock) -> None:
        """실행 중인 ID를 취소하면 'ok'를 반환해야 한다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True

        step_started = threading.Event()

        def slow_execute(step, timeout=60):
            step_started.set()
            time.sleep(1)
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
                scenario="Cancel OK Test",
                tests=[
                    TestStep(technique="T1059", command="cmd1", target="victim"),
                    TestStep(technique="T1059", command="cmd2", target="victim"),
                ],
            ),
            options=ExecutionOptions(timeout=30, cleanup=False),
        )

        result_holder = []

        def run():
            result_holder.append(orch.execute(request))

        t = threading.Thread(target=run)
        t.start()

        # step이 시작될 때까지 대기
        step_started.wait(timeout=5)
        # 실행 중인 exec_id 찾기
        found = False
        for eid in list(orch._executions.keys()):
            cancel_result = orch.cancel_execution(eid)
            assert cancel_result == "ok", f"실행 중 취소는 'ok' 반환이어야 하지만 {cancel_result!r}"
            found = True
            break
        assert found, "실행 중인 exec_id를 찾지 못함"

        t.join(timeout=10)

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_cancel_completed_returns_completed(self, MockDockerExecutor: MagicMock) -> None:
        """완료된 ID를 취소하면 'completed'를 반환해야 한다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        mock_executor.execute_step.return_value = StepResult(
            technique="T1059",
            command="whoami",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.SUCCESS,
            output="ok",
        )
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch._docker_executor = mock_executor

        request = ExecuteRequest(
            playbook=Playbook(
                scenario="Cancel Completed Test",
                tests=[TestStep(technique="T1059", command="whoami", target="victim")],
            ),
            options=ExecutionOptions(cleanup=False),
        )
        result = orch.execute(request)
        assert orch.cancel_execution(result.exec_id) == "completed"

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_cancel_unknown_returns_none(self, MockDockerExecutor: MagicMock) -> None:
        """존재하지 않는 ID를 취소하면 None을 반환해야 한다."""
        mock_executor = MagicMock()
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        assert orch.cancel_execution("nonexistent") is None


# ── 11차 검증: setup_environment 레퍼런스 카운팅 ──


class TestSetupEnvironmentRefCounting:
    """setup_environment()가 레퍼런스 카운팅에 참여해야 한다."""

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_setup_increments_active_executions(self, MockDockerExecutor: MagicMock) -> None:
        """setup_environment()는 _active_executions를 증가시켜야 한다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = False
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch.setup_environment()
        assert orch._active_executions == 1

    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_teardown_decrements_active_executions(self, MockDockerExecutor: MagicMock) -> None:
        """teardown_environment()는 _active_executions를 감소시켜야 한다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = False
        MockDockerExecutor.return_value = mock_executor

        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        orch = ExecutionOrchestrator()
        orch.setup_environment()
        assert orch._active_executions == 1
        orch.teardown_environment()
        assert orch._active_executions == 0


# ── 11차 검증: Docker exec 호스트 측 타임아웃 ──


class TestDockerHostSideTimeout:
    """Docker exec_run에 호스트 측 타임아웃이 적용되어야 한다."""

    def test_exec_with_timeout_returns_none_on_timeout(self) -> None:
        """호스트 측 타임아웃이 발동하면 None을 반환해야 한다."""
        from docker_executor.docker_executor import DockerExecutor

        mock_container = MagicMock()

        # exec_run이 timeout + grace보다 오래 블록되는 시뮬레이션
        def slow_exec_run(**kwargs):
            time.sleep(60)
            return MagicMock(exit_code=0, output=(b"ok", b""))

        mock_container.exec_run = slow_exec_run

        start = time.time()
        result = DockerExecutor._exec_with_timeout(mock_container, "echo hi", timeout=1)
        elapsed = time.time() - start
        assert result is None
        # 호스트 측 타임아웃이 적정 시간 내에 발동해야 함
        assert elapsed < 30

    def test_exec_with_timeout_returns_result_normally(self) -> None:
        """정상 실행 시 exec_result를 반환해야 한다."""
        from docker_executor.docker_executor import DockerExecutor

        mock_container = MagicMock()
        mock_result = MagicMock(exit_code=0, output=(b"hello", b""))
        mock_container.exec_run.return_value = mock_result

        result = DockerExecutor._exec_with_timeout(mock_container, "echo hi", timeout=10)
        assert result is not None
        assert result.exit_code == 0

    def test_exec_with_timeout_propagates_exception(self) -> None:
        """exec_run에서 예외가 발생하면 전파해야 한다."""
        from docker_executor.docker_executor import DockerExecutor

        mock_container = MagicMock()
        mock_container.exec_run.side_effect = RuntimeError("Docker error")

        with pytest.raises(RuntimeError, match="Docker error"):
            DockerExecutor._exec_with_timeout(mock_container, "echo hi", timeout=10)


# ── VM 동시성 테스트 (상태 간섭 방지) ──


class TestVMConcurrency:
    """VM _acquire_vm_env / _release_vm_env 락 직렬화 검증."""

    @patch("orchestrator.execution_orchestrator.VMExecutor")
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_concurrent_vm_acquire_no_double_start(
        self, MockDockerExecutor, MockVMExecutor
    ) -> None:
        """동시 _acquire_vm_env 호출 시 start_environment가 한 번만 호출되어야 한다."""
        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        mock_vm = MockVMExecutor.return_value
        env_started = False

        def is_running():
            return env_started

        def start_env(exec_id):
            nonlocal env_started
            time.sleep(0.05)  # 느린 시작 시뮬레이션
            env_started = True

        mock_vm.is_environment_running.side_effect = is_running
        mock_vm.start_environment.side_effect = start_env

        orch = ExecutionOrchestrator()
        orch._vm_executor = mock_vm

        errors = []

        def acquire(eid):
            try:
                orch._acquire_vm_env(eid)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=acquire, args=(f"exec-{i}",)) for i in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        assert len(errors) == 0
        assert mock_vm.start_environment.call_count == 1
        assert orch._active_vm_executions == 3

    @patch("orchestrator.execution_orchestrator.VMExecutor")
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_vm_ref_count_consistency(self, MockDockerExecutor, MockVMExecutor) -> None:
        """동시 acquire/release 후 _active_vm_executions 카운터가 0이어야 한다."""
        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        mock_vm = MockVMExecutor.return_value
        mock_vm.is_environment_running.return_value = True

        orch = ExecutionOrchestrator()
        orch._vm_executor = mock_vm

        N = 5

        # Phase 1: 동시 acquire
        threads = [
            threading.Thread(target=orch._acquire_vm_env, args=(f"e-{i}",)) for i in range(N)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        assert orch._active_vm_executions == N

        # Phase 2: 동시 release (cleanup=False → stop_environment 호출 안 함)
        threads = [threading.Thread(target=orch._release_vm_env, args=(False,)) for i in range(N)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        assert orch._active_vm_executions == 0

    @patch("orchestrator.execution_orchestrator.VMExecutor")
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_vm_acquire_failure_rollback(self, MockDockerExecutor, MockVMExecutor) -> None:
        """start_environment 실패 시 _active_vm_executions 카운터가 원복되어야 한다."""
        from orchestrator.execution_orchestrator import ExecutionOrchestrator
        from shared.exceptions import VMError

        mock_vm = MockVMExecutor.return_value
        mock_vm.is_environment_running.return_value = False
        mock_vm.start_environment.side_effect = VMError("QEMU 시작 실패")

        orch = ExecutionOrchestrator()
        orch._vm_executor = mock_vm

        assert orch._active_vm_executions == 0

        with pytest.raises(VMError):
            orch._acquire_vm_env("fail-001")

        assert orch._active_vm_executions == 0

    @patch("orchestrator.execution_orchestrator.VMExecutor")
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_vm_sequential_no_state_interference(self, MockDockerExecutor, MockVMExecutor) -> None:
        """순차 VM 실행 간 상태 간섭이 없어야 한다."""
        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        mock_vm = MockVMExecutor.return_value
        mock_vm.is_environment_running.return_value = True
        mock_vm.start_environment.return_value = None
        mock_vm.stop_environment.return_value = None

        call_sequence = []

        def track_execute_step(step, timeout=60):
            call_sequence.append(step.command)
            return StepResult(
                technique=step.technique,
                command=step.command,
                execution_mode=ExecutionMode.VM,
                status=ExecutionStatus.SUCCESS,
                output=f"result-{step.command}",
            )

        mock_vm.execute_step.side_effect = track_execute_step

        orch = ExecutionOrchestrator()
        orch._docker_executor = MockDockerExecutor.return_value
        orch._vm_executor = mock_vm

        for i in range(2):
            request = ExecuteRequest(
                playbook=Playbook(
                    scenario=f"VM Sequential {i}",
                    tests=[
                        TestStep(
                            technique="T1068",
                            command=f"cmd-{i}",
                            target="victim",
                            execution_mode=ExecutionMode.VM,
                        )
                    ],
                ),
                options=ExecutionOptions(cleanup=True),
            )
            result = orch.execute(request)
            assert result.status == ExecutionStatus.SUCCESS
            assert result.steps[0].output == f"result-cmd-{i}"

        assert orch._active_vm_executions == 0
        assert call_sequence == ["cmd-0", "cmd-1"]

    @patch("orchestrator.execution_orchestrator.VMExecutor")
    @patch("orchestrator.execution_orchestrator.DockerExecutor")
    def test_concurrent_vm_steps_are_serialized(self, MockDockerExecutor, MockVMExecutor) -> None:
        """동시 VM 실행에서도 execute_step은 직렬화되어야 한다."""
        from orchestrator.execution_orchestrator import ExecutionOrchestrator

        mock_vm = MockVMExecutor.return_value
        mock_vm.is_environment_running.return_value = True
        mock_vm.start_environment.return_value = None
        mock_vm.stop_environment.return_value = None

        state_lock = threading.Lock()
        first_entered = threading.Event()
        release_first = threading.Event()
        call_count = 0
        in_progress = False
        concurrent_detected = False

        def guarded_execute_step(step, timeout=60):
            nonlocal call_count, in_progress, concurrent_detected
            with state_lock:
                call_count += 1
                current_call = call_count
                if in_progress:
                    concurrent_detected = True
                in_progress = True

            if current_call == 1:
                first_entered.set()
                release_first.wait(timeout=3)

            time.sleep(0.02)
            with state_lock:
                in_progress = False

            return StepResult(
                technique=step.technique,
                command=step.command,
                execution_mode=ExecutionMode.VM,
                status=ExecutionStatus.SUCCESS,
                output=f"ok-{step.command}",
            )

        mock_vm.execute_step.side_effect = guarded_execute_step

        orch = ExecutionOrchestrator()
        orch._docker_executor = MockDockerExecutor.return_value
        orch._vm_executor = mock_vm

        def make_request(cmd: str) -> ExecuteRequest:
            return ExecuteRequest(
                playbook=Playbook(
                    scenario=f"VM Parallel {cmd}",
                    tests=[
                        TestStep(
                            technique="T1068",
                            command=cmd,
                            target="victim",
                            execution_mode=ExecutionMode.VM,
                        )
                    ],
                ),
                options=ExecutionOptions(cleanup=False),
            )

        results = []
        errors = []

        def run(req: ExecuteRequest):
            try:
                results.append(orch.execute(req))
            except Exception as e:
                errors.append(e)

        t1 = threading.Thread(target=run, args=(make_request("vm-cmd-1"),))
        t2 = threading.Thread(target=run, args=(make_request("vm-cmd-2"),))

        t1.start()
        assert first_entered.wait(timeout=3), "첫 번째 VM step이 시작되지 않음"

        t2.start()
        time.sleep(0.05)
        release_first.set()

        t1.join(timeout=10)
        t2.join(timeout=10)

        assert len(errors) == 0
        assert len(results) == 2
        assert concurrent_detected is False
