"""DSL YAML/JSON 파일을 로드하고 파싱.

Scenario DSL v1.1 (scenario 키) 과 legacy (metadata 키) 양쪽을 지원.
"""
import json
import os
from typing import Dict, Any

import yaml


def load_dsl(filepath: str) -> Dict[str, Any]:
    """DSL 파일을 로드하여 정규화된 구조를 반환.

    Args:
        filepath: DSL 파일 경로 (.yaml 또는 .json)

    Returns:
        {
            "metadata":     {...},       # 항상 존재 (v1.1/legacy 공통)
            "scenario":     {...},       # v1.1 전용, legacy는 {}
            "assets":       {...},       # v1.1 전용, legacy는 {}
            "dsl_version":  str,         # v1.1 전용, legacy는 "legacy"
            "attack_chain": [...],       # 항상 존재
        }

    Raises:
        FileNotFoundError: 파일이 없는 경우
        ValueError: 잘못된 형식인 경우
    """
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"DSL 파일을 찾을 수 없습니다: {filepath}")

    ext = os.path.splitext(filepath)[1].lower()

    with open(filepath, "r", encoding="utf-8") as f:
        if ext in (".yaml", ".yml"):
            data = yaml.safe_load(f)
        elif ext == ".json":
            data = json.load(f)
        else:
            raise ValueError(f"지원하지 않는 파일 형식: {ext}")

    if not isinstance(data, dict):
        raise ValueError("DSL 파일의 최상위가 dict가 아닙니다")

    # ── 포맷 판별 ─────────────────────────────────────────────────────────────
    if "scenario" in data and "dsl_version" in data:
        return _parse_v1(data)
    else:
        return _parse_legacy(data)


def _parse_v1(data: Dict[str, Any]) -> Dict[str, Any]:
    """Scenario DSL v1.1 형식 파싱."""
    scenario_block = data.get("scenario", {})
    attack_chain = data.get("attack_chain", [])

    _validate_steps(attack_chain)

    # scenario 블록 → metadata 구조로 정규화 (하위 호환)
    metadata = {
        "name": scenario_block.get("name", "Unnamed Scenario"),
        "description": "; ".join(scenario_block.get("objective", [])),
        "severity": scenario_block.get("severity", "medium"),
        "scenario_type": scenario_block.get("scenario_type", "linear"),
    }

    return {
        "dsl_version": data.get("dsl_version", "scenario-dsl/1.1"),
        "scenario": scenario_block,
        "assets": data.get("assets", {}),
        "metadata": metadata,
        "attack_chain": attack_chain,
    }


def _parse_legacy(data: Dict[str, Any]) -> Dict[str, Any]:
    """Legacy 형식 파싱 (metadata + attack_chain)."""
    metadata = data.get("metadata", {})
    attack_chain = data.get("attack_chain", [])

    _validate_steps(attack_chain)

    return {
        "dsl_version": "legacy",
        "scenario": {},
        "assets": {},
        "metadata": metadata,
        "attack_chain": attack_chain,
    }


def _validate_steps(attack_chain: list) -> None:
    """attack_chain 기본 검증."""
    if not attack_chain:
        raise ValueError("attack_chain이 비어있습니다")

    for step in attack_chain:
        technique = step.get("technique", {})
        step_ref = step.get("id") or step.get("step", "?")
        if not technique.get("id"):
            raise ValueError(f"step '{step_ref}'에 technique.id가 없습니다")
