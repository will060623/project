"""템플릿 변수 치환 — {{VARIABLE_NAME}} 패턴을 실제 값으로 변환.

Playbook 명령어에 포함된 {{VAR}} 패턴을 환경 변수 값으로 치환한다.
중첩 변수는 지원하지 않으며, 단일 패스 문자열 치환을 수행한다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# {{VARIABLE_NAME}} 패턴 — 중괄호 2개로 감싼 대문자/숫자/언더스코어
_TEMPLATE_RE = re.compile(r"\{\{([A-Z][A-Z0-9_]*)\}\}")


@dataclass
class ResolveResult:
    """변수 치환 결과."""

    resolved_command: str
    substitutions: dict[str, str] = field(default_factory=dict)
    unresolved: list[str] = field(default_factory=list)


def resolve_command(
    command: str,
    variables: dict[str, str],
) -> ResolveResult:
    """단일 명령어의 {{VAR}} 패턴을 치환한다.

    Args:
        command: 치환할 명령어 문자열.
        variables: 변수명 → 값 매핑 (병합 완료 상태).

    Returns:
        ResolveResult: 치환 결과.
    """
    substitutions: dict[str, str] = {}
    unresolved: list[str] = []

    def _replacer(match: re.Match) -> str:
        var_name = match.group(1)
        if var_name in variables:
            value = variables[var_name]
            substitutions[var_name] = value
            return value
        unresolved.append(var_name)
        return str(match.group(0))

    resolved = _TEMPLATE_RE.sub(_replacer, command)

    return ResolveResult(
        resolved_command=resolved,
        substitutions=substitutions,
        unresolved=unresolved,
    )


def build_variable_context(
    defaults: dict[str, str],
    playbook_vars: dict[str, str] | None = None,
    request_vars: dict[str, str] | None = None,
) -> dict[str, str]:
    """우선순위에 따라 변수 컨텍스트를 병합한다.

    우선순위: request > playbook > defaults

    Args:
        defaults: 환경 기본 변수 (config.DEFAULT_VARIABLES).
        playbook_vars: Playbook YAML의 variables 섹션.
        request_vars: API 요청의 variables 파라미터.

    Returns:
        병합된 변수 dict.
    """
    merged = dict(defaults)
    if playbook_vars:
        merged.update(playbook_vars)
    if request_vars:
        merged.update(request_vars)
    return merged
