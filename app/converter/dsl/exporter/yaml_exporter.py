"""YAML exporter for attack scenario DSL — Scenario DSL v1.1 schema."""

import re
from typing import Any

import yaml

# ── Target inference ─────────────────────────────────────────────────────────
# 기법 ID → 실행 대상(victim/attacker)
_TARGET_MAP: dict[str, str] = {
    # Initial Access / C2 / Tool Delivery: 공격자 머신에서 실행
    "T1190": "attacker",
    "T1566.001": "attacker",
    "T1566.002": "attacker",
    "T1133": "attacker",
    "T1078": "attacker",
    "T1105": "attacker",
    "T1570": "attacker",
    "T1110.001": "attacker",
    "T1110.003": "attacker",
    "T1071.001": "attacker",
    "T1071.004": "attacker",
    # Discovery: 피해자 머신에서 실행 (post-exploitation)
    "T1082": "victim",
    "T1016": "victim",
    "T1018": "victim",
    "T1057": "victim",
    "T1083": "victim",
    "T1087": "victim",
    "T1049": "victim",
    "T1033": "victim",
    "T1007": "victim",
    "T1046": "victim",
    "T1069": "victim",
    "T1124": "victim",
    # Credential Access
    "T1003.001": "victim",
    "T1003.003": "victim",
    "T1552.001": "victim",
    "T1552.004": "victim",
    "T1555": "victim",
    # Persistence
    "T1547.001": "victim",
    "T1543.003": "victim",
    "T1053.005": "victim",
    "T1505.003": "victim",
    "T1136.001": "victim",
    "T1136.002": "victim",
    # Privilege Escalation
    "T1548.002": "victim",
    "T1134.001": "victim",
    "T1055": "victim",
    # Defense Evasion
    "T1562.001": "victim",
    "T1070.004": "victim",
    "T1218.011": "victim",
    # Lateral Movement
    "T1021.001": "victim",
    "T1021.002": "victim",
    "T1021.004": "victim",
    # Collection / Exfiltration
    "T1560.001": "victim",
    "T1005": "victim",
    "T1041": "victim",
    "T1048": "victim",
    # Execution
    "T1059.001": "victim",
    "T1059.003": "victim",
    "T1047": "victim",
}

_ATTACKER_SIDE_TACTICS = {"TA0001", "TA0011"}  # Initial Access, Command and Control


def _infer_target(technique_id: str, tactic_id: str) -> str:
    if technique_id in _TARGET_MAP:
        return _TARGET_MAP[technique_id]
    parent = technique_id.split(".")[0]
    if parent != technique_id and parent in _TARGET_MAP:
        return _TARGET_MAP[parent]
    if tactic_id in _ATTACKER_SIDE_TACTICS:
        return "attacker"
    return "victim"


# ── Safety inference ─────────────────────────────────────────────────────────
# 기법 ID → 안전등급 (harmless / risky / destructive)
_SAFETY_MAP: dict[str, str] = {
    # harmless: 읽기 전용 정찰
    "T1082": "harmless",
    "T1016": "harmless",
    "T1018": "harmless",
    "T1057": "harmless",
    "T1083": "harmless",
    "T1087": "harmless",
    "T1049": "harmless",
    "T1033": "harmless",
    "T1007": "harmless",
    "T1046": "harmless",
    "T1069": "harmless",
    "T1124": "harmless",
    "T1552.001": "harmless",
    "T1552.004": "harmless",
    # destructive: 삭제·암호화·보안 도구 비활성화
    "T1070": "destructive",  # File Deletion (하위 포함)
    "T1486": "destructive",  # Ransomware
    "T1485": "destructive",  # Data Destruction
    "T1531": "destructive",  # Account Access Removal
    "T1562": "destructive",  # Impair Defenses (방화벽·AV 중지)
}


def _infer_safety(technique_id: str) -> str:
    if technique_id in _SAFETY_MAP:
        return _SAFETY_MAP[technique_id]
    parent = technique_id.split(".")[0]
    if parent != technique_id and parent in _SAFETY_MAP:
        return _SAFETY_MAP[parent]
    return "risky"


# ── on_fail inference ────────────────────────────────────────────────────────
# 초기 침투 실패 시 후속 단계가 의미 없으므로 stop
_STOP_TACTICS = {"TA0001"}  # Initial Access


def _infer_on_fail(technique_id: str, tactic_id: str) -> str:
    if tactic_id in _STOP_TACTICS:
        return "stop"
    return "continue"


# ── Scenario ID helper ────────────────────────────────────────────────────────
def _make_scenario_id(name: str) -> str:
    """시나리오 이름으로부터 파일-friendly ID 생성."""
    slug = re.sub(r"\s+", "-", name.strip())
    slug = re.sub(r"[^\w\-]", "", slug)
    return f"scn-{slug[:40]}" if slug else "scn-001"


# ── Main exporter ─────────────────────────────────────────────────────────────
class YamlExporter:
    """Parser 출력 dict를 Scenario DSL v1.1 YAML로 변환."""

    def export(self, data: dict[str, Any]) -> str:
        """dict → YAML 문자열 반환."""
        doc = self._build_v1_schema(data)

        yaml.add_representer(
            type(None),
            lambda dumper, v: dumper.represent_scalar("tag:yaml.org,2002:null", ""),
        )
        return yaml.dump(
            doc,
            default_flow_style=False,
            allow_unicode=True,
            sort_keys=False,
            indent=2,
            width=120,
        )

    def export_to_file(self, data: dict[str, Any], filepath: str) -> None:
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(self.export(data))

    # ── internal ──────────────────────────────────────────────────────────────

    def _build_v1_schema(self, data: dict[str, Any]) -> dict[str, Any]:
        """파서 출력 dict를 Scenario DSL v1.1 구조로 변환."""
        metadata = data.get("metadata", {})
        raw_steps = data.get("attack_chain", [])

        scenario_name = metadata.get("name", "unnamed-scenario")
        description = metadata.get("description", "")

        # objective: 설명이 있으면 한 줄 요약, 없으면 플레이스홀더
        objective = [description] if description else ["시나리오 목표를 입력하세요"]

        # atomic_tests 포맷: step의 'id' 필드(GUID) → step_id(step-NN) 매핑 구성
        guid_to_step_id: dict[str, str] = {}
        for i, step in enumerate(raw_steps):
            step_num = step.get("step", i + 1)
            step_id = f"step-{step_num:02d}"
            guid = step.get("id", "")
            if guid and not guid.startswith("step-"):
                guid_to_step_id[guid] = step_id

        enhanced_steps = [
            self._enhance_step(i + 1, step, guid_to_step_id) for i, step in enumerate(raw_steps)
        ]

        return {
            "dsl_version": "scenario-dsl/1.1",
            "scenario": {
                "id": _make_scenario_id(scenario_name),
                "name": scenario_name,
                "objective": objective,
                "scope": {
                    "environment": "docker",
                    "sandbox_only": True,
                },
                "severity": metadata.get("severity", "medium"),
                "scenario_type": metadata.get("scenario_type", "linear"),
                "safety_default": "risky",
            },
            "assets": {
                "victim": {"kind": "container", "selector": "victim"},
                "attacker": {"kind": "container", "selector": "attacker"},
            },
            "attack_chain": enhanced_steps,
        }

    def _enhance_step(
        self,
        idx: int,
        step: dict[str, Any],
        guid_to_step_id: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """개별 step에 v1.1 필드를 추가."""
        step_num = step.get("step", idx)
        step_id = f"step-{step_num:02d}"

        technique_id = step.get("technique", {}).get("id", "")
        tactic_id = step.get("tactic", "")

        # parameters → inputs (rename, 하위 호환)
        inputs = step.get("inputs", step.get("parameters", {})) or {}
        explicit_target = str(step.get("target") or "").strip().lower()
        target = (
            explicit_target
            if explicit_target in {"victim", "attacker"}
            else _infer_target(technique_id, tactic_id)
        )
        expected_output = step.get("expected_output")
        execution_mode_raw = step.get("execution_mode") or inputs.get("execution_mode")
        execution_mode = str(execution_mode_raw).strip().lower() if execution_mode_raw else None
        if execution_mode not in {"docker", "vm"}:
            execution_mode = None

        # depends_on: GUID 목록이면 step_id로 변환, 아니면 그대로 사용
        raw_depends = step.get("depends_on", []) or []
        if guid_to_step_id and raw_depends:
            resolved_depends = [guid_to_step_id.get(d, d) for d in raw_depends]
        else:
            resolved_depends = list(raw_depends)

        raw_control = step.get("control", {}) or {}
        timeout = raw_control.get("timeout_sec", 30)
        try:
            timeout_sec = int(timeout)
        except (TypeError, ValueError):
            timeout_sec = 30
        timeout_sec = max(1, min(timeout_sec, 3600))
        safety = str(raw_control.get("safety") or _infer_safety(technique_id)).strip().lower()
        if safety not in {"harmless", "risky", "destructive", "blocked"}:
            safety = _infer_safety(technique_id)
        on_fail = (
            str(raw_control.get("on_fail") or _infer_on_fail(technique_id, tactic_id))
            .strip()
            .lower()
        )
        if on_fail != "stop":
            on_fail = "continue"

        return {
            "id": step_id,
            "step": step_num,
            "name": step.get("name", ""),
            "tactic": tactic_id,
            "technique": step.get("technique", {}),
            "description": step.get("description", ""),
            "target": target,
            "inputs": inputs,
            "expected_output": expected_output,
            "execution_mode": execution_mode,
            "template_ref": None,
            "depends_on": resolved_depends,
            "control": {
                "safety": safety,
                "on_fail": on_fail,
                "timeout_sec": timeout_sec,
            },
        }
