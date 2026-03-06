from __future__ import annotations

from pathlib import Path

from app.converter.playbook.converter.safety_policy import ExecutionSafetyPolicy
from app.converter.playbook.converter.template_mapper import TemplateMapper
from app.executor.local_executor import execute_playbook


def _collect_events(playbook_ir: dict) -> list[dict]:
    return list(execute_playbook(playbook_ir))


def test_local_executor_dependency_and_expected_output_semantics() -> None:
    playbook_ir = {
        "playbook_name": "b-phase-dependency",
        "steps": [
            {
                "step": 1,
                "step_id": "step-01",
                "technique_id": "T1005",
                "executor": "bash",
                "command": "echo ok",
                "expected_output": "ok",
                "control": {
                    "safety": "harmless",
                    "on_fail": "continue",
                    "timeout_sec": 3,
                },
                "depends_on": [],
            },
            {
                "step": 2,
                "step_id": "step-02",
                "technique_id": "T1033",
                "executor": "bash",
                "command": "echo done",
                "expected_output": "^MUST_NOT_MATCH$",
                "control": {
                    "safety": "harmless",
                    "on_fail": "continue",
                    "timeout_sec": 3,
                },
                "depends_on": ["step-01"],
            },
            {
                "step": 3,
                "step_id": "step-03",
                "technique_id": "T1018",
                "executor": "bash",
                "command": "echo skipped",
                "control": {
                    "safety": "harmless",
                    "on_fail": "continue",
                    "timeout_sec": 3,
                },
                "depends_on": ["step-02"],
            },
        ],
    }

    events = _collect_events(playbook_ir)
    step_results = [event for event in events if event.get("type") == "step_result"]
    by_step = {row["step_ref"]: row for row in step_results}

    assert by_step["step-01"]["status"] == "success"
    assert by_step["step-02"]["status"] == "failure"
    assert by_step["step-03"]["status"] == "skipped_dependency"

    done_event = next(event for event in events if event.get("type") == "done")
    summary = done_event["summary"]
    assert summary == {
        "total": 3,
        "success": 1,
        "failure": 1,
        "dry_run": 0,
        "skipped": 1,
    }


def test_local_executor_cleanup_failure_emits_cleanup_result_and_fails_step() -> None:
    playbook_ir = {
        "playbook_name": "b-phase-cleanup",
        "steps": [
            {
                "step": 1,
                "step_id": "step-01",
                "technique_id": "T1005",
                "executor": "bash",
                "command": "echo run",
                "cleanup_command": "exit 1",
                "control": {
                    "safety": "harmless",
                    "on_fail": "continue",
                    "timeout_sec": 3,
                },
            }
        ],
    }

    events = _collect_events(playbook_ir)
    cleanup_event = next(event for event in events if event.get("type") == "cleanup_result")
    step_event = next(event for event in events if event.get("type") == "step_result")

    assert cleanup_event["status"] == "failure"
    assert step_event["status"] == "failure"
    assert "[CLEANUP failure]" in step_event["stderr"]


def test_local_executor_blocked_step_stops_when_on_fail_stop() -> None:
    playbook_ir = {
        "playbook_name": "b-phase-blocked",
        "steps": [
            {
                "step": 1,
                "step_id": "step-01",
                "technique_id": "T9999",
                "executor": "bash",
                "command": "rm -rf /tmp/never",
                "control": {"safety": "harmless", "on_fail": "stop", "timeout_sec": 3},
            },
            {
                "step": 2,
                "step_id": "step-02",
                "technique_id": "T1005",
                "executor": "bash",
                "command": "echo should-not-run",
                "control": {
                    "safety": "harmless",
                    "on_fail": "continue",
                    "timeout_sec": 3,
                },
            },
        ],
    }

    events = _collect_events(playbook_ir)
    step_results = [event for event in events if event.get("type") == "step_result"]

    assert len(step_results) == 1
    assert step_results[0]["step_ref"] == "step-01"
    assert step_results[0]["status"] == "blocked"
    assert any(event.get("type") == "abort" for event in events)
    assert all(event.get("step_ref") != "step-02" for event in step_results)

    done_event = next(event for event in events if event.get("type") == "done")
    assert done_event["summary"]["total"] == 2
    assert done_event["summary"]["failure"] == 1


def test_safety_policy_priority_blocked_over_explicit_and_allowlist(
    tmp_path: Path,
) -> None:
    policy_file = tmp_path / "execution_policy.yaml"
    policy_file.write_text(
        "\n".join(
            [
                "default_safety: risky",
                "harmless_techniques:",
                "  - T1005",
                "harmless_command_patterns:",
                "  - '^\\\\s*echo\\\\b'",
                "blocked_command_patterns:",
                "  - 'danger'",
            ]
        ),
        encoding="utf-8",
    )

    policy = ExecutionSafetyPolicy(policy_path=policy_file)

    allowlisted = policy.decide(
        technique_id="T1005",
        command="uname -a",
        requested_safety=None,
    )
    assert allowlisted.safety == "harmless"
    assert allowlisted.reason == "harmless_technique_allowlist"

    blocked = policy.decide(
        technique_id="T1005",
        command="danger operation",
        requested_safety="harmless",
    )
    assert blocked.safety == "blocked"
    assert blocked.reason == "blocked_command_pattern"

    requested_blocked = policy.decide(
        technique_id="T1005",
        command="echo test",
        requested_safety="blocked",
    )
    assert requested_blocked.safety == "blocked"
    assert requested_blocked.reason == "requested=blocked"


def test_template_mapper_normalizes_control_with_policy_and_bounds() -> None:
    mapper = TemplateMapper(db_path=":memory:")

    control = mapper._normalize_control(
        step_control={"on_fail": "STOP", "timeout_sec": "99999"},
        technique_id="T1005",
        command="echo hello",
    )

    assert control["safety"] == "harmless"
    assert control["safety_reason"] == "harmless_technique_allowlist"
    assert control["on_fail"] == "stop"
    assert control["timeout_sec"] == 3600
