"""템플릿 JSON 스키마 검증."""
from typing import Dict, Any, List

REQUIRED_FIELDS = [
    "schema_version",
    "technique_id",
    "technique_name",
    "tactic",
    "platforms",
    "description",
    "atomic_tests",
    "execution_summary",
    "generated_at",
    "generation_mode",
]

REQUIRED_TACTIC_FIELDS = ["id", "name"]

REQUIRED_SUMMARY_FIELDS = [
    "executor_types",
    "has_cleanup",
    "requires_elevation",
    "total_tests",
    "argument_count",
]


def validate_template(template: Dict[str, Any]) -> List[str]:
    """템플릿 JSON을 검증. 오류 목록 반환 (빈 리스트 = 유효).

    Args:
        template: 검증할 템플릿 dict

    Returns:
        오류 메시지 리스트
    """
    errors = []

    # 필수 최상위 필드 확인
    for field in REQUIRED_FIELDS:
        if field not in template:
            errors.append(f"필수 필드 누락: {field}")

    if errors:
        return errors

    # technique_id 형식 확인
    tid = template["technique_id"]
    if not tid or not tid.startswith("T"):
        errors.append(f"잘못된 technique_id 형식: {tid}")

    # tactic 구조 확인
    tactic = template["tactic"]
    if not isinstance(tactic, dict):
        errors.append("tactic은 dict여야 합니다")
    else:
        for field in REQUIRED_TACTIC_FIELDS:
            if field not in tactic:
                errors.append(f"tactic에 필수 필드 누락: {field}")

    # platforms 확인
    if not isinstance(template["platforms"], list):
        errors.append("platforms는 list여야 합니다")

    # atomic_tests 확인
    if not isinstance(template["atomic_tests"], list):
        errors.append("atomic_tests는 list여야 합니다")

    # execution_summary 확인
    summary = template["execution_summary"]
    if not isinstance(summary, dict):
        errors.append("execution_summary는 dict여야 합니다")
    else:
        for field in REQUIRED_SUMMARY_FIELDS:
            if field not in summary:
                errors.append(f"execution_summary에 필수 필드 누락: {field}")

    return errors
