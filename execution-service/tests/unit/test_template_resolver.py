"""template_resolver 단위 테스트."""

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT.parent))

from common.config import DEFAULT_VARIABLES
from common.template_resolver import (
    ResolveResult,
    build_variable_context,
    resolve_command,
)


# ── resolve_command 기본 치환 ──


class TestResolveCommandBasic:
    """기본 변수 치환 동작."""

    def test_single_variable(self) -> None:
        """단일 변수를 치환한다."""
        result = resolve_command("nmap {{VICTIM_IP}}", {"VICTIM_IP": "10.10.0.3"})
        assert result.resolved_command == "nmap 10.10.0.3"
        assert result.substitutions == {"VICTIM_IP": "10.10.0.3"}
        assert result.unresolved == []

    def test_multiple_variables(self) -> None:
        """복수 변수를 치환한다."""
        variables = {"VICTIM_USER": "victim", "VICTIM_IP": "10.10.0.3"}
        result = resolve_command(
            "ssh {{VICTIM_USER}}@{{VICTIM_IP}}", variables
        )
        assert result.resolved_command == "ssh victim@10.10.0.3"
        assert result.substitutions == variables

    def test_same_variable_twice(self) -> None:
        """동일 변수가 반복되면 모두 치환한다."""
        result = resolve_command(
            "ping {{VICTIM_IP}} && curl {{VICTIM_IP}}",
            {"VICTIM_IP": "10.10.0.3"},
        )
        assert result.resolved_command == "ping 10.10.0.3 && curl 10.10.0.3"

    def test_no_variables(self) -> None:
        """변수가 없으면 원본을 그대로 반환한다."""
        result = resolve_command("whoami", {"VICTIM_IP": "10.10.0.3"})
        assert result.resolved_command == "whoami"
        assert result.substitutions == {}
        assert result.unresolved == []

    def test_empty_command(self) -> None:
        """빈 명령어도 처리한다."""
        result = resolve_command("", {"VICTIM_IP": "10.10.0.3"})
        assert result.resolved_command == ""

    def test_variable_at_start(self) -> None:
        """명령어 시작 위치의 변수."""
        result = resolve_command("{{VICTIM_IP}}:80", {"VICTIM_IP": "10.10.0.3"})
        assert result.resolved_command == "10.10.0.3:80"

    def test_variable_at_end(self) -> None:
        """명령어 끝 위치의 변수."""
        result = resolve_command("curl http://{{VICTIM_IP}}", {"VICTIM_IP": "10.10.0.3"})
        assert result.resolved_command == "curl http://10.10.0.3"

    def test_adjacent_variables(self) -> None:
        """연속된 변수."""
        result = resolve_command(
            "{{VICTIM_USER}}{{VICTIM_PASSWORD}}",
            {"VICTIM_USER": "admin", "VICTIM_PASSWORD": "pass"},
        )
        assert result.resolved_command == "adminpass"

    def test_variable_inside_quotes(self) -> None:
        """따옴표 안의 변수도 치환한다 (문자열 레벨 치환)."""
        result = resolve_command(
            "echo '{{VICTIM_IP}}'", {"VICTIM_IP": "10.10.0.3"}
        )
        assert result.resolved_command == "echo '10.10.0.3'"


# ── 미해결 변수 ──


class TestUnresolvedVariables:
    """미해결 변수 감지."""

    def test_single_unresolved(self) -> None:
        """미해결 변수를 감지한다."""
        result = resolve_command("nmap {{UNKNOWN_VAR}}", {})
        assert result.resolved_command == "nmap {{UNKNOWN_VAR}}"
        assert result.unresolved == ["UNKNOWN_VAR"]
        assert result.substitutions == {}

    def test_mixed_resolved_and_unresolved(self) -> None:
        """일부 해결, 일부 미해결."""
        result = resolve_command(
            "ssh {{USER}}@{{HOST}}", {"USER": "victim"}
        )
        assert result.resolved_command == "ssh victim@{{HOST}}"
        assert result.substitutions == {"USER": "victim"}
        assert result.unresolved == ["HOST"]


# ── 엣지 케이스 ──


class TestEdgeCases:
    """패턴 매칭 엣지 케이스."""

    def test_bash_variable_not_matched(self) -> None:
        """bash ${VAR}는 치환하지 않는다."""
        result = resolve_command("echo ${HOME}", {"HOME": "/root"})
        assert result.resolved_command == "echo ${HOME}"
        assert result.substitutions == {}

    def test_single_brace_not_matched(self) -> None:
        """단일 중괄호는 치환하지 않는다."""
        result = resolve_command("echo {VICTIM_IP}", {"VICTIM_IP": "10.10.0.3"})
        assert result.resolved_command == "echo {VICTIM_IP}"

    def test_unclosed_brace_not_matched(self) -> None:
        """닫히지 않은 중괄호."""
        result = resolve_command("echo {{VICTIM_IP", {"VICTIM_IP": "10.10.0.3"})
        assert result.resolved_command == "echo {{VICTIM_IP"

    def test_lowercase_not_matched(self) -> None:
        """소문자 변수명은 매칭하지 않는다."""
        result = resolve_command("echo {{lowercase}}", {"lowercase": "val"})
        assert result.resolved_command == "echo {{lowercase}}"

    def test_empty_variable_value(self) -> None:
        """빈 문자열 값으로 치환 가능."""
        result = resolve_command("echo {{LOOT_DIR}}/file", {"LOOT_DIR": ""})
        assert result.resolved_command == "echo /file"
        assert result.substitutions == {"LOOT_DIR": ""}

    def test_no_recursive_expansion(self) -> None:
        """변수 값에 포함된 {{X}}는 재치환하지 않는다."""
        result = resolve_command(
            "echo {{CMD}}",
            {"CMD": "{{VICTIM_IP}}", "VICTIM_IP": "10.10.0.3"},
        )
        assert result.resolved_command == "echo {{VICTIM_IP}}"

    def test_brace_expansion_not_affected(self) -> None:
        """bash brace expansion {a,b}는 건드리지 않는다."""
        result = resolve_command(
            "zip $HOME/data.zip /var/log/{w,b}tmp", {}
        )
        assert result.resolved_command == "zip $HOME/data.zip /var/log/{w,b}tmp"

    def test_json_like_not_affected(self) -> None:
        """JSON 스타일 중괄호는 건드리지 않는다."""
        result = resolve_command('echo {"key": "value"}', {})
        assert result.resolved_command == 'echo {"key": "value"}'


# ── build_variable_context 우선순위 ──


class TestBuildVariableContext:
    """변수 컨텍스트 병합 우선순위."""

    def test_defaults_only(self) -> None:
        """기본값만 사용."""
        ctx = build_variable_context({"A": "1", "B": "2"})
        assert ctx == {"A": "1", "B": "2"}

    def test_playbook_overrides_default(self) -> None:
        """Playbook 변수가 기본값을 덮어쓴다."""
        ctx = build_variable_context(
            defaults={"A": "1", "B": "2"},
            playbook_vars={"A": "override"},
        )
        assert ctx["A"] == "override"
        assert ctx["B"] == "2"

    def test_request_overrides_playbook(self) -> None:
        """요청 변수가 Playbook 변수를 덮어쓴다."""
        ctx = build_variable_context(
            defaults={"A": "1"},
            playbook_vars={"A": "playbook"},
            request_vars={"A": "request"},
        )
        assert ctx["A"] == "request"

    def test_request_overrides_default(self) -> None:
        """요청 변수가 기본값을 덮어쓴다."""
        ctx = build_variable_context(
            defaults={"A": "1"},
            request_vars={"A": "request"},
        )
        assert ctx["A"] == "request"

    def test_all_three_levels(self) -> None:
        """세 레벨 모두에서 서로 다른 변수를 병합한다."""
        ctx = build_variable_context(
            defaults={"A": "d_a", "B": "d_b"},
            playbook_vars={"B": "p_b", "C": "p_c"},
            request_vars={"C": "r_c", "D": "r_d"},
        )
        assert ctx == {"A": "d_a", "B": "p_b", "C": "r_c", "D": "r_d"}

    def test_none_playbook_and_request_vars(self) -> None:
        """None 전달 시 기본값만 사용."""
        ctx = build_variable_context(
            defaults={"A": "1"},
            playbook_vars=None,
            request_vars=None,
        )
        assert ctx == {"A": "1"}


# ── DEFAULT_VARIABLES 검증 ──


class TestDefaultVariables:
    """config.DEFAULT_VARIABLES 무결성 검증."""

    def test_essential_keys_exist(self) -> None:
        """필수 변수가 모두 정의되어 있다."""
        required = [
            "ATTACKER_IP", "VICTIM_IP", "ATTACKER_HOST", "VICTIM_HOST",
            "SSH_PORT", "HTTP_PORT", "FTP_PORT",
            "VICTIM_USER", "VICTIM_PASSWORD",
        ]
        for key in required:
            assert key in DEFAULT_VARIABLES, f"필수 변수 누락: {key}"

    def test_all_values_are_strings(self) -> None:
        """모든 값이 문자열이다."""
        for key, value in DEFAULT_VARIABLES.items():
            assert isinstance(value, str), f"{key}의 값이 str이 아님: {type(value)}"

    def test_ips_are_valid(self) -> None:
        """IP 주소 형식이 올바르다."""
        import ipaddress

        for key in ("ATTACKER_IP", "VICTIM_IP", "GATEWAY"):
            ipaddress.ip_address(DEFAULT_VARIABLES[key])

    def test_resolve_with_defaults(self) -> None:
        """DEFAULT_VARIABLES로 실제 명령어를 치환한다."""
        result = resolve_command(
            "nmap -sT {{VICTIM_IP}} -p {{SSH_PORT}},{{HTTP_PORT}}",
            DEFAULT_VARIABLES,
        )
        assert result.resolved_command == "nmap -sT 10.10.0.3 -p 22,80"
