"""Orchestrator 템플릿 치환 + 출력 검증 + 결과 영속화 통합 테스트."""

import json
import sys
import tempfile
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

from orchestrator.execution_orchestrator import ExecutionOrchestrator


def _make_playbook(
    commands: list[str],
    variables: dict[str, str] | None = None,
) -> Playbook:
    """테스트용 Playbook을 생성한다."""
    steps = [
        TestStep(technique=f"T{i:04d}", command=cmd, target="attacker")
        for i, cmd in enumerate(commands, start=1)
    ]
    return Playbook(
        scenario="Test",
        tests=steps,
        variables=variables or {},
    )


def _make_request(
    playbook: Playbook,
    variables: dict[str, str] | None = None,
) -> ExecuteRequest:
    return ExecuteRequest(
        playbook=playbook,
        options=ExecutionOptions(timeout=60, cleanup=False),
        variables=variables or {},
    )


# ── _resolve_playbook_commands 단위 테스트 ──


class TestResolvePlaybookCommands:
    """Orchestrator의 _resolve_playbook_commands 메서드."""

    def setup_method(self) -> None:
        self.orch = ExecutionOrchestrator()

    def test_resolves_default_variables(self) -> None:
        """기본 환경 변수가 치환된다."""
        playbook = _make_playbook(["nmap {{VICTIM_IP}}"])
        request = _make_request(playbook)
        resolved = self.orch._resolve_playbook_commands(playbook, request.variables)
        assert resolved[0].command == "nmap 10.10.0.3"

    def test_playbook_variables_override_defaults(self) -> None:
        """Playbook 변수가 기본값을 덮어쓴다."""
        playbook = _make_playbook(
            ["curl {{VICTIM_IP}}"],
            variables={"VICTIM_IP": "192.168.1.100"},
        )
        request = _make_request(playbook)
        resolved = self.orch._resolve_playbook_commands(playbook, request.variables)
        assert resolved[0].command == "curl 192.168.1.100"

    def test_request_variables_override_playbook(self) -> None:
        """요청 변수가 Playbook 변수를 덮어쓴다."""
        playbook = _make_playbook(
            ["curl {{VICTIM_IP}}"],
            variables={"VICTIM_IP": "192.168.1.100"},
        )
        request = _make_request(playbook, variables={"VICTIM_IP": "172.16.0.5"})
        resolved = self.orch._resolve_playbook_commands(playbook, request.variables)
        assert resolved[0].command == "curl 172.16.0.5"

    def test_unresolved_variables_raise_error(self) -> None:
        """미해결 변수가 있으면 ValueError를 발생시킨다."""
        playbook = _make_playbook(["ssh {{UNKNOWN_HOST}}"])
        request = _make_request(playbook)
        with pytest.raises(ValueError, match="미해결 템플릿 변수"):
            self.orch._resolve_playbook_commands(playbook, request.variables)

    def test_original_step_not_modified(self) -> None:
        """원본 TestStep은 변경되지 않는다."""
        playbook = _make_playbook(["nmap {{VICTIM_IP}}"])
        request = _make_request(playbook)
        self.orch._resolve_playbook_commands(playbook, request.variables)
        assert playbook.tests[0].command == "nmap {{VICTIM_IP}}"

    def test_no_template_passes_through(self) -> None:
        """템플릿이 없는 명령은 그대로 통과한다."""
        playbook = _make_playbook(["whoami"])
        request = _make_request(playbook)
        resolved = self.orch._resolve_playbook_commands(playbook, request.variables)
        assert resolved[0].command == "whoami"

    def test_expected_output_template_resolved(self) -> None:
        """expected_output의 템플릿 변수도 치환된다."""
        step = TestStep(
            technique="T0001",
            command="id {{VICTIM_USER}}",
            target="victim",
            expected_output="uid=.*{{VICTIM_USER}}",
        )
        playbook = Playbook(scenario="Test", tests=[step])
        request = _make_request(playbook)
        resolved = self.orch._resolve_playbook_commands(playbook, request.variables)
        assert resolved[0].expected_output == "uid=.*victim"

    def test_expected_output_none_stays_none(self) -> None:
        """expected_output이 None이면 치환 없이 None 유지."""
        playbook = _make_playbook(["whoami"])
        request = _make_request(playbook)
        resolved = self.orch._resolve_playbook_commands(playbook, request.variables)
        assert resolved[0].expected_output is None


# ── Safety Guard + 템플릿 통합 ──


class TestSafetyGuardWithTemplates:
    """템플릿 치환 후 Safety Guard가 치환된 명령을 검사한다."""

    def setup_method(self) -> None:
        self.orch = ExecutionOrchestrator()

    @patch.object(ExecutionOrchestrator, "docker_executor", new_callable=lambda: property(lambda self: MagicMock()))
    def test_dangerous_variable_value_gets_blocked(self, _mock_exec) -> None:
        """변수 값이 위험 명령으로 확장되면 BLOCKED 처리된다."""
        playbook = _make_playbook(
            ["{{CMD}}"],
            variables={"CMD": "rm -rf /"},
        )
        request = _make_request(playbook)
        result = self.orch.execute(request)
        blocked_steps = [s for s in result.steps if s.status == ExecutionStatus.BLOCKED]
        assert len(blocked_steps) >= 1

    def test_safe_variable_value_allowed(self) -> None:
        """안전한 변수 값은 실행이 허용된다."""
        mock_executor = MagicMock()
        mock_executor.is_environment_running.return_value = True
        mock_executor.execute_step.return_value = StepResult(
            technique="T0001",
            command="whoami",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.SUCCESS,
            output="root",
        )
        self.orch._docker_executor = mock_executor
        playbook = _make_playbook(
            ["{{CMD}}"],
            variables={"CMD": "whoami"},
        )
        request = _make_request(playbook)
        result = self.orch.execute(request)
        assert any(s.status == ExecutionStatus.SUCCESS for s in result.steps)


# ── 하위 호환성 ──


class TestBackwardCompatibility:
    """variables 필드 없는 기존 데이터와의 호환성."""

    def test_playbook_without_variables_field(self) -> None:
        """variables 없는 Playbook 생성이 가능하다."""
        playbook = Playbook(
            scenario="Test",
            tests=[TestStep(technique="T1046", command="nmap 10.10.0.3", target="attacker")],
        )
        assert playbook.variables == {}

    def test_request_without_variables_field(self) -> None:
        """variables 없는 ExecuteRequest 생성이 가능하다."""
        playbook = Playbook(
            scenario="Test",
            tests=[TestStep(technique="T1046", command="nmap 10.10.0.3", target="attacker")],
        )
        request = ExecuteRequest(playbook=playbook)
        assert request.variables == {}

    def test_existing_yaml_loads_without_variables(self) -> None:
        """variables 섹션 없는 기존 YAML 파일이 정상 로드된다."""
        yaml_path = PROJECT_ROOT / "data" / "playbooks" / "recon.yaml"
        if yaml_path.exists():
            playbook = ExecutionOrchestrator.load_playbook_from_yaml(str(yaml_path))
            assert playbook.variables == {}
            assert len(playbook.tests) > 0


# ── expected_output 검증 ──


def _make_playbook_with_expected(
    command: str,
    expected_output: str | None = None,
) -> Playbook:
    """expected_output이 포함된 테스트용 Playbook을 생성한다."""
    step = TestStep(
        technique="T0001",
        command=command,
        target="attacker",
        expected_output=expected_output,
    )
    return Playbook(scenario="Test", tests=[step])


class TestExpectedOutputValidation:
    """expected_output 필드를 이용한 출력 검증 테스트."""

    def setup_method(self) -> None:
        self.orch = ExecutionOrchestrator()
        self.mock_executor = MagicMock()
        self.mock_executor.is_environment_running.return_value = True
        self.orch._docker_executor = self.mock_executor

    def _run(self, command: str, output: str, expected_output: str | None) -> "ExecutionResult":
        self.mock_executor.execute_step.return_value = StepResult(
            technique="T0001",
            command=command,
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.SUCCESS,
            output=output,
        )
        playbook = _make_playbook_with_expected(command, expected_output)
        request = _make_request(playbook)
        return self.orch.execute(request)

    def test_matching_pattern_stays_success(self) -> None:
        """출력이 expected_output 패턴과 매칭되면 SUCCESS 유지."""
        result = self._run("whoami", "root", r"root")
        assert result.steps[0].status == ExecutionStatus.SUCCESS

    def test_non_matching_pattern_becomes_failed(self) -> None:
        """출력이 expected_output 패턴과 불일치하면 FAILED로 변경."""
        result = self._run("whoami", "nobody", r"root")
        step = result.steps[0]
        assert step.status == ExecutionStatus.FAILED
        assert "출력 검증 실패" in step.error
        assert step.output == "nobody"  # 원본 출력은 보존

    def test_no_expected_output_ignores_validation(self) -> None:
        """expected_output이 None이면 검증을 건너뛴다."""
        result = self._run("whoami", "anything", None)
        assert result.steps[0].status == ExecutionStatus.SUCCESS

    def test_regex_pattern_matching(self) -> None:
        """정규식 패턴이 정상 작동한다."""
        result = self._run("id", "uid=0(root) gid=0(root)", r"uid=\d+\(root\)")
        assert result.steps[0].status == ExecutionStatus.SUCCESS

    def test_partial_match_succeeds(self) -> None:
        """re.search이므로 부분 매칭이면 SUCCESS."""
        result = self._run("cat /etc/passwd", "root:x:0:0:root\nvictim:x:1000", r"victim")
        assert result.steps[0].status == ExecutionStatus.SUCCESS

    def test_empty_output_fails_with_pattern(self) -> None:
        """출력이 비어있으면 어떤 패턴이든 FAILED."""
        result = self._run("echo", "", r".+")
        assert result.steps[0].status == ExecutionStatus.FAILED

    def test_invalid_regex_pattern_becomes_failed(self) -> None:
        """잘못된 정규식 패턴은 FAILED + 오류 메시지."""
        result = self._run("whoami", "root", r"[invalid")
        step = result.steps[0]
        assert step.status == ExecutionStatus.FAILED
        assert "정규식 오류" in step.error

    def test_failed_step_skips_output_validation(self) -> None:
        """실행 자체가 실패한 step은 출력 검증을 건너뛴다."""
        self.mock_executor.execute_step.return_value = StepResult(
            technique="T0001",
            command="false",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.FAILED,
            output="",
            error="exit code 1",
        )
        playbook = _make_playbook_with_expected("false", r"should_not_matter")
        request = _make_request(playbook)
        result = self.orch.execute(request)
        step = result.steps[0]
        assert step.status == ExecutionStatus.FAILED
        assert "출력 검증 실패" not in step.error

    def test_overall_result_failed_on_output_mismatch(self) -> None:
        """출력 검증 실패 시 전체 결과도 FAILED."""
        result = self._run("whoami", "nobody", r"root")
        assert result.status == ExecutionStatus.FAILED


# ── 실행 결과 영속화 ──


class TestResultPersistence:
    """실행 결과가 JSON 파일로 영속 저장되는지 검증."""

    def setup_method(self) -> None:
        self.orch = ExecutionOrchestrator()
        self.mock_executor = MagicMock()
        self.mock_executor.is_environment_running.return_value = True
        self.mock_executor.execute_step.return_value = StepResult(
            technique="T0001",
            command="whoami",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.SUCCESS,
            output="root",
        )
        self.orch._docker_executor = self.mock_executor
        self._tmpdir = tempfile.mkdtemp()

    def _run(self, command: str = "whoami") -> "ExecutionResult":
        playbook = _make_playbook([command])
        request = _make_request(playbook)
        with patch.object(
            ExecutionOrchestrator,
            "_get_log_dir",
            return_value=Path(self._tmpdir),
        ):
            return self.orch.execute(request)

    def test_result_saved_to_json_file(self) -> None:
        """실행 완료 시 JSON 파일이 생성된다."""
        result = self._run()
        log_path = Path(self._tmpdir) / f"{result.exec_id}.json"
        assert log_path.exists()

    def test_json_file_contains_valid_result(self) -> None:
        """저장된 JSON이 올바른 ExecutionResult 구조이다."""
        result = self._run()
        log_path = Path(self._tmpdir) / f"{result.exec_id}.json"
        data = json.loads(log_path.read_text(encoding="utf-8"))
        assert data["exec_id"] == result.exec_id
        assert data["scenario"] == "Test"
        assert data["status"] == "success"
        assert len(data["steps"]) == 1
        assert data["steps"][0]["technique"] == "T0001"

    def test_json_file_roundtrip(self) -> None:
        """JSON 파일에서 ExecutionResult를 다시 로드할 수 있다."""
        result = self._run()
        with patch.object(
            ExecutionOrchestrator,
            "_get_log_dir",
            return_value=Path(self._tmpdir),
        ):
            loaded = ExecutionOrchestrator.load_result_from_file(result.exec_id)
        assert loaded is not None
        assert loaded.exec_id == result.exec_id
        assert loaded.status == result.status
        assert len(loaded.steps) == len(result.steps)

    def test_get_execution_falls_back_to_file(self) -> None:
        """메모리에서 evict된 결과도 파일에서 조회된다."""
        result = self._run()
        # 메모리에서 제거
        with self.orch._lock:
            del self.orch._executions[result.exec_id]
        # 파일에서 조회
        with patch.object(
            ExecutionOrchestrator,
            "_get_log_dir",
            return_value=Path(self._tmpdir),
        ):
            loaded = self.orch.get_execution(result.exec_id)
        assert loaded is not None
        assert loaded.exec_id == result.exec_id

    def test_nonexistent_exec_id_returns_none(self) -> None:
        """존재하지 않는 ID는 메모리/파일 모두 None."""
        with patch.object(
            ExecutionOrchestrator,
            "_get_log_dir",
            return_value=Path(self._tmpdir),
        ):
            assert self.orch.get_execution("nonexistent") is None

    def test_persist_failure_does_not_affect_result(self) -> None:
        """파일 저장 실패해도 실행 결과는 정상 반환된다."""
        with patch.object(
            ExecutionOrchestrator,
            "_get_log_dir",
            return_value=Path("/nonexistent/path/that/fails"),
        ):
            playbook = _make_playbook(["whoami"])
            request = _make_request(playbook)
            result = self.orch.execute(request)
        assert result.status == ExecutionStatus.SUCCESS

    def test_failed_execution_also_persisted(self) -> None:
        """실패한 실행도 JSON으로 저장된다."""
        self.mock_executor.execute_step.return_value = StepResult(
            technique="T0001",
            command="false",
            execution_mode=ExecutionMode.DOCKER,
            status=ExecutionStatus.FAILED,
            output="",
            error="exit code 1",
        )
        result = self._run("false")
        log_path = Path(self._tmpdir) / f"{result.exec_id}.json"
        assert log_path.exists()
        data = json.loads(log_path.read_text(encoding="utf-8"))
        assert data["status"] == "failed"
