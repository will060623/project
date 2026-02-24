"""Atomic Red Team YAML 파일을 파싱하여 정규화된 dict로 변환."""
import yaml
from typing import Dict, Any, List, Optional


def parse_atomic_yaml(filepath: str) -> Dict[str, Any]:
    """Atomic Red Team YAML 파일을 파싱.

    Returns:
        {
            "attack_technique": "T1059.001",
            "display_name": "...",
            "atomic_tests": [정규화된 테스트 목록]
        }
    """
    with open(filepath, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    return {
        "attack_technique": data.get("attack_technique", ""),
        "display_name": data.get("display_name", ""),
        "atomic_tests": [
            _normalize_test(test)
            for test in data.get("atomic_tests", [])
        ],
    }


def _normalize_test(test: Dict[str, Any]) -> Dict[str, Any]:
    """단일 atomic test를 정규화."""
    executor = test.get("executor", {})

    return {
        "test_name": test.get("name", ""),
        "test_guid": test.get("auto_generated_guid", ""),
        "supported_platforms": [
            p.lower() for p in test.get("supported_platforms", [])
        ],
        "input_arguments": _normalize_arguments(
            test.get("input_arguments")
        ),
        "executor": {
            "name": executor.get("name", "manual"),
            "elevation_required": executor.get("elevation_required", False),
            "command": executor.get("command") or executor.get("steps", ""),
            "cleanup_command": executor.get("cleanup_command"),
        },
        "dependencies": [
            {
                "description": dep.get("description", ""),
                "prereq_command": dep.get("prereq_command", ""),
                "get_prereq_command": dep.get("get_prereq_command", ""),
            }
            for dep in test.get("dependencies", [])
        ],
    }


def _normalize_arguments(
    args: Optional[Dict[str, Any]]
) -> Dict[str, Dict[str, str]]:
    """input_arguments를 정규화."""
    if not args:
        return {}
    result = {}
    for name, info in args.items():
        if isinstance(info, dict):
            result[name] = {
                "description": str(info.get("description", "")),
                "type": str(info.get("type", "string")).lower(),
                "default": str(info.get("default", "")),
            }
    return result
