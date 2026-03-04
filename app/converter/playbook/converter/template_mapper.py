"""DSL step의 technique을 템플릿 DB에서 매핑하고 명령어를 치환."""
import json
import re
import sqlite3
from typing import Dict, Any, Optional, List

from ..config import TEMPLATE_DB_PATH


class TemplateMapper:
    """DSL attack_chain step을 템플릿 DB의 atomic test와 매핑."""

    def __init__(self, db_path: str = TEMPLATE_DB_PATH):
        self.db_path = db_path

    def _get_template(self, technique_id: str) -> Optional[Dict[str, Any]]:
        """templates.db에서 직접 템플릿을 조회."""
        conn = sqlite3.connect(self.db_path)
        row = conn.execute(
            "SELECT template_json FROM templates WHERE technique_id = ?",
            (technique_id,),
        ).fetchone()
        conn.close()
        if row:
            return json.loads(row[0])
        return None

    def map_step(
        self,
        step: Dict[str, Any],
        platform: str = "windows",
    ) -> Dict[str, Any]:
        """단일 DSL step을 템플릿과 매핑하여 실행 정보를 반환."""
        technique_id = step.get("technique", {}).get("id", "")
        technique_name = step.get("technique", {}).get("name", "")
        # v1.1: inputs / legacy: parameters 양쪽 지원
        dsl_params = step.get("inputs", step.get("parameters", {})) or {}

        # 템플릿 DB에서 조회
        template = self._get_template(technique_id)

        if template is None:
            return self._unmapped_step(step)

        # 플랫폼에 맞는 atomic test 선택
        test = self._select_test(
            template.get("atomic_tests", []), platform
        )

        if test is None:
            return self._unmapped_step(step)

        # #{param} 플레이스홀더 치환
        executor = test.get("executor", {})
        command = self._substitute_params(
            executor.get("command", ""),
            dsl_params,
            test.get("input_arguments", {}),
        )
        cleanup = self._substitute_params(
            executor.get("cleanup_command") or "",
            dsl_params,
            test.get("input_arguments", {}),
        )

        return {
            # ── 기존 필드 ──────────────────────────────────────────────────
            "step": step.get("step", 0),
            "technique_id": technique_id,
            "technique_name": technique_name or template.get("technique_name", ""),
            "tactic": step.get("name", template.get("tactic", {}).get("name", "")),
            "description": step.get("description", ""),
            "executor": executor.get("name", "manual"),
            "command": command,
            "cleanup_command": cleanup if cleanup else None,
            "elevation_required": executor.get("elevation_required", False),
            "parameters": dsl_params,
            "test_name": test.get("test_name", ""),
            "mapped": True,
            # ── v1.1 패스스루 필드 ─────────────────────────────────────────
            "step_id": step.get("id", f"step-{step.get('step', 0):02d}"),
            "target_hint": step.get("target", ""),
            "control": step.get("control", {
                "safety": "risky",
                "on_fail": "continue",
                "timeout_sec": 30,
            }),
            "depends_on": step.get("depends_on", []),
        }

    def _select_test(
        self, atomic_tests: List[Dict], platform: str
    ) -> Optional[Dict[str, Any]]:
        """플랫폼에 맞는 atomic test를 선택."""
        platform = platform.lower()

        # 1. 플랫폼 일치하는 테스트 중 command가 있는 것
        for test in atomic_tests:
            platforms = test.get("supported_platforms", [])
            executor = test.get("executor", {})
            if platform in platforms and executor.get("command"):
                return test

        # 2. 플랫폼 무관하게 command가 있는 첫 번째 테스트
        for test in atomic_tests:
            executor = test.get("executor", {})
            if executor.get("command"):
                return test

        return None

    def _substitute_params(
        self,
        command: str,
        dsl_params: Dict[str, Any],
        input_arguments: Dict[str, Any],
    ) -> str:
        """#{param} 플레이스홀더를 실제 값으로 치환.

        우선순위: DSL parameters > input_arguments default
        """
        if not command:
            return command

        def replace_match(match):
            param_name = match.group(1)
            if param_name in dsl_params:
                return str(dsl_params[param_name])
            arg_info = input_arguments.get(param_name, {})
            if isinstance(arg_info, dict) and "default" in arg_info:
                return str(arg_info["default"])
            return match.group(0)

        return re.sub(r"#\{(\w+)\}", replace_match, command)

    def _unmapped_step(self, step: Dict[str, Any]) -> Dict[str, Any]:
        """템플릿에 없는 기법의 step.

        atomic_tests 포맷처럼 parameters에 'command'가 이미 있으면
        해당 커맨드를 그대로 사용한다.
        """
        dsl_params = step.get("inputs", step.get("parameters", {})) or {}

        # atomic_tests 포맷: parameters['command']에 실제 명령어가 있는 경우 우선 사용
        provided_command = dsl_params.get("command", "")
        if provided_command:
            command = provided_command
            executor_name = step.get("executor", "sh")
        else:
            command = f"# [MANUAL] {step.get('technique', {}).get('id', '')} - 템플릿 없음, 수동 실행 필요"
            executor_name = "manual"

        cleanup = dsl_params.get("cleanup_command") or None

        return {
            # ── 기존 필드 ──────────────────────────────────────────────────
            "step": step.get("step", 0),
            "technique_id": step.get("technique", {}).get("id", ""),
            "technique_name": step.get("technique", {}).get("name", ""),
            "tactic": step.get("name", ""),
            "description": step.get("description", ""),
            "executor": executor_name,
            "command": command,
            "cleanup_command": cleanup,
            "elevation_required": step.get("elevation_required", False),
            "parameters": dsl_params,
            "test_name": "",
            "mapped": bool(provided_command),
            # ── v1.1 패스스루 필드 ─────────────────────────────────────────
            "step_id": step.get("id", f"step-{step.get('step', 0):02d}"),
            "target_hint": step.get("target", dsl_params.get("target", "")),
            "control": step.get("control", {
                "safety": "risky",
                "on_fail": "continue",
                "timeout_sec": 30,
            }),
            "depends_on": step.get("depends_on", []),
        }
