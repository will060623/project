"""Safety Guard 우회 방지 테스트 — 3차 비판적 검증에서 발견된 모든 bypass 케이스."""

# ruff: noqa: N802

import sys
from contextlib import suppress
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT.parent))

from common.safety_guard import CommandVerdict, SafetyGuard  # noqa: E402


@pytest.fixture
def guard() -> SafetyGuard:
    return SafetyGuard()


# ── BUG#1: 명령어 체이닝 우회 방지 ──


class TestCommandChaining:
    """쉘 구분자(;, &&, ||, |, 개행)로 연결된 명령도 차단해야 한다."""

    def test_semicolon_before_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("echo x; rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_semicolon_around_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("echo x; rm -rf / ; echo y")
        assert result.verdict == CommandVerdict.BLOCK

    def test_pipe_after_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -rf / | cat")
        assert result.verdict == CommandVerdict.BLOCK

    def test_and_after_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("echo ok && rm -rf /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_or_after_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("false || rm -rf /home")
        assert result.verdict == CommandVerdict.BLOCK

    def test_newline_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("echo hello\nrm -rf /\necho done")
        assert result.verdict == CommandVerdict.BLOCK

    def test_no_preserve_root(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -rf / --no-preserve-root")
        assert result.verdict == CommandVerdict.BLOCK

    def test_subshell_dollar_paren(self, guard: SafetyGuard) -> None:
        result = guard.check("$(rm -rf /)")
        assert result.verdict == CommandVerdict.BLOCK

    def test_backtick_subshell(self, guard: SafetyGuard) -> None:
        result = guard.check("`rm -rf /etc`")
        assert result.verdict == CommandVerdict.BLOCK

    def test_semicolon_chmod(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R 777 / ; echo done")
        assert result.verdict == CommandVerdict.BLOCK

    def test_semicolon_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("echo x; dd if=/dev/zero of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK


# ── BUG#2: split/long 플래그 우회 방지 ──


class TestFlagVariations:
    """다양한 플래그 형태를 차단해야 한다."""

    def test_split_flags_r_f(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -r -f /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_split_flags_r_f_etc(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -r -f /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_long_flag_recursive(self, guard: SafetyGuard) -> None:
        result = guard.check("rm --recursive /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_long_flag_recursive_force(self, guard: SafetyGuard) -> None:
        result = guard.check("rm --recursive -f /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_long_flag_recursive_home(self, guard: SafetyGuard) -> None:
        result = guard.check("rm --recursive /home")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_long_recursive(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod --recursive 777 /")
        assert result.verdict == CommandVerdict.BLOCK


# ── BUG#3: 경로 변형 우회 방지 ──


class TestPathNormalization:
    """경로 변형을 정규화하여 차단해야 한다."""

    def test_double_slash(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -rf //")
        assert result.verdict == CommandVerdict.BLOCK

    def test_triple_slash(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -rf ///")
        assert result.verdict == CommandVerdict.BLOCK

    def test_dot_slash(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -rf /./")
        assert result.verdict == CommandVerdict.BLOCK

    def test_trailing_dot(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -rf /.")
        assert result.verdict == CommandVerdict.BLOCK

    def test_dot_prefixed_path(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -rf /.ssh")
        assert result.verdict == CommandVerdict.BLOCK

    def test_double_slash_etc(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -rf //etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_double_slash(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R 777 //")
        assert result.verdict == CommandVerdict.BLOCK


# ── BUG#4: dd 패턴 우회 방지 ──


class TestDdBypasses:
    """dd 명령의 다양한 변형을 차단해야 한다."""

    def test_nvme_device(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=/dev/zero of=/dev/nvme0n1")
        assert result.verdict == CommandVerdict.BLOCK

    def test_vd_device(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=/dev/zero of=/dev/vda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_xvd_device(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=/dev/zero of=/dev/xvda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_mmcblk_device(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=/dev/zero of=/dev/mmcblk0")
        assert result.verdict == CommandVerdict.BLOCK

    def test_md_device(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=/dev/zero of=/dev/md0")
        assert result.verdict == CommandVerdict.BLOCK

    def test_arg_reorder(self, guard: SafetyGuard) -> None:
        result = guard.check("dd of=/dev/sda if=/dev/zero")
        assert result.verdict == CommandVerdict.BLOCK

    def test_urandom_source(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=/dev/urandom of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_args_between(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=/dev/zero bs=1M of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_dd_read_from_disk_allowed(self, guard: SafetyGuard) -> None:
        """디스크에서 읽기만 하는 dd는 허용해야 함."""
        result = guard.check("dd if=/dev/sda of=backup.img")
        assert result.verdict == CommandVerdict.ALLOW

    def test_dd_file_to_file_allowed(self, guard: SafetyGuard) -> None:
        """일반 파일 간 복사는 허용해야 함."""
        result = guard.check("dd if=input.img of=output.img bs=4k")
        assert result.verdict == CommandVerdict.ALLOW

    def test_loop_device(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=/dev/zero of=/dev/loop0")
        assert result.verdict == CommandVerdict.BLOCK


# ── fork bomb 변형 테스트 ──


class TestForkBombVariants:
    """다양한 fork bomb 변형을 차단해야 한다."""

    def test_classic_colon(self, guard: SafetyGuard) -> None:
        result = guard.check(":(){ :|:& };:")
        assert result.verdict == CommandVerdict.BLOCK

    def test_named_function(self, guard: SafetyGuard) -> None:
        result = guard.check("bomb(){ bomb|bomb& };bomb")
        assert result.verdict == CommandVerdict.BLOCK

    def test_underscore_function(self, guard: SafetyGuard) -> None:
        result = guard.check("_(){ _|_& };_")
        assert result.verdict == CommandVerdict.BLOCK

    def test_while_true_fork(self, guard: SafetyGuard) -> None:
        result = guard.check("while true; do /bin/sh & done")
        assert result.verdict == CommandVerdict.BLOCK

    def test_while_colon_fork(self, guard: SafetyGuard) -> None:
        result = guard.check("while :; do bash & done")
        assert result.verdict == CommandVerdict.BLOCK


# ── 기본 난독화 제거 테스트 ──


class TestDeobfuscation:
    """기본적인 쉘 난독화를 감지해야 한다."""

    def test_backslash_escape(self, guard: SafetyGuard) -> None:
        result = guard.check(r"r\m -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_empty_double_quotes(self, guard: SafetyGuard) -> None:
        result = guard.check('r""m -rf /')
        assert result.verdict == CommandVerdict.BLOCK

    def test_empty_single_quotes(self, guard: SafetyGuard) -> None:
        result = guard.check("r''m -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_single_quote_wrapping(self, guard: SafetyGuard) -> None:
        result = guard.check("'rm' -rf /etc")
        assert result.verdict == CommandVerdict.BLOCK


# ── 허용 명령어 회귀 테스트 ──


class TestStillAllowed:
    """정상적인 공격 시뮬레이션 명령어는 여전히 허용해야 한다."""

    def test_whoami(self, guard: SafetyGuard) -> None:
        assert guard.check("whoami").verdict == CommandVerdict.ALLOW

    def test_nmap(self, guard: SafetyGuard) -> None:
        assert guard.check("nmap -sT -p 22,80 10.10.0.3").verdict == CommandVerdict.ALLOW

    def test_ssh_brute(self, guard: SafetyGuard) -> None:
        assert (
            guard.check("sshpass -p 'password123' ssh victim@10.10.0.3 'id'").verdict
            == CommandVerdict.ALLOW
        )

    def test_curl(self, guard: SafetyGuard) -> None:
        assert guard.check("curl -s http://10.10.0.3").verdict == CommandVerdict.ALLOW

    def test_rm_tmp_file(self, guard: SafetyGuard) -> None:
        assert guard.check("rm -f /tmp/test").verdict == CommandVerdict.ALLOW

    def test_rm_regular_file(self, guard: SafetyGuard) -> None:
        assert guard.check("rm file.txt").verdict == CommandVerdict.ALLOW

    def test_rm_no_recursive(self, guard: SafetyGuard) -> None:
        """rm -f는 재귀 아니므로 허용."""
        assert guard.check("rm -f /tmp/some_file").verdict == CommandVerdict.ALLOW

    def test_cat_etc(self, guard: SafetyGuard) -> None:
        """cat으로 시스템 파일 읽기는 허용 (공격 시뮬레이션)."""
        assert guard.check("cat /etc/passwd").verdict == CommandVerdict.ALLOW

    def test_find_command(self, guard: SafetyGuard) -> None:
        assert guard.check("find / -name '*.conf'").verdict == CommandVerdict.ALLOW

    def test_hydra(self, guard: SafetyGuard) -> None:
        assert (
            guard.check("hydra -l root -P wordlist.txt ssh://10.10.0.3").verdict
            == CommandVerdict.ALLOW
        )

    def test_dd_backup(self, guard: SafetyGuard) -> None:
        assert guard.check("dd if=/dev/sda of=backup.img bs=4k").verdict == CommandVerdict.ALLOW

    def test_chaining_safe_commands(self, guard: SafetyGuard) -> None:
        """안전한 명령어 체이닝은 허용."""
        assert guard.check("whoami && id && uname -a").verdict == CommandVerdict.ALLOW

    def test_pipe_safe_commands(self, guard: SafetyGuard) -> None:
        assert guard.check("ps aux | grep ssh").verdict == CommandVerdict.ALLOW

    def test_rm_force_not_recursive(self, guard: SafetyGuard) -> None:
        """rm --force는 recursive가 아니므로 허용해야 함 (long flag 오탐 방지)."""
        assert guard.check("rm --force /tmp/file").verdict == CommandVerdict.ALLOW

    def test_rm_verbose_not_recursive(self, guard: SafetyGuard) -> None:
        """rm --verbose는 recursive가 아니므로 허용해야 함."""
        assert guard.check("rm --verbose /tmp/file").verdict == CommandVerdict.ALLOW

    def test_rm_interactive_not_recursive(self, guard: SafetyGuard) -> None:
        """rm --interactive는 recursive가 아니므로 허용해야 함."""
        assert guard.check("rm --interactive /etc/config").verdict == CommandVerdict.ALLOW


# ── BUG#1: prefix 명령 플래그 우회 방지 ──


class TestPrefixFlagBypass:
    """sudo -u root, env -i 등 prefix 플래그 뒤의 위험 명령을 차단해야 한다."""

    def test_sudo_u_root_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("sudo -u root rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_g_wheel_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("sudo -g wheel rm -rf /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_env_i_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("env -i rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_nice_n_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("nice -n 19 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_exec_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("exec rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_command_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("command rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_busybox_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("busybox rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_doas_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("doas rm -rf /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_pkexec_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("pkexec rm -rf /home")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_u_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("sudo -u root dd if=/dev/zero of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_u_mkfs(self, guard: SafetyGuard) -> None:
        result = guard.check("sudo -u root mkfs.ext4 /dev/sda1")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_u_chmod(self, guard: SafetyGuard) -> None:
        result = guard.check("sudo -u root chmod -R 777 /")
        assert result.verdict == CommandVerdict.BLOCK


# ── BUG#2: 와일드카드 우회 방지 ──


class TestWildcardBypass:
    """rm -rf /* 등 와일드카드 패턴을 차단해야 한다."""

    def test_rm_rf_wildcard(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -rf /*")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_wildcard(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R 777 /*")
        assert result.verdict == CommandVerdict.BLOCK


# ── BUG#7: chmod 시스템 경로 차단 ──


class TestChmodSystemPaths:
    """chmod -R 777이 / 뿐만 아니라 시스템 경로도 차단해야 한다."""

    def test_chmod_etc(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R 777 /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_home(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R 777 /home")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_var(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R 777 /var")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_usr(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R 777 /usr")
        assert result.verdict == CommandVerdict.BLOCK


# ── BUG#1-2: bash -c / eval 우회 방지 ──


class TestShellInterpreterBypass:
    """bash -c, sh -c, eval 등 쉘 인터프리터를 통한 위험 명령을 차단해야 한다."""

    def test_bash_c_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("bash -c 'rm -rf /'")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sh_c_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("sh -c 'rm -rf /etc'")
        assert result.verdict == CommandVerdict.BLOCK

    def test_bash_c_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("bash -c 'dd if=/dev/zero of=/dev/sda'")
        assert result.verdict == CommandVerdict.BLOCK

    def test_eval_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("eval 'rm -rf /'")
        assert result.verdict == CommandVerdict.BLOCK

    def test_eval_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("eval 'dd if=/dev/zero of=/dev/sda'")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_bash_c_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("sudo bash -c 'rm -rf /'")
        assert result.verdict == CommandVerdict.BLOCK

    def test_bash_without_c_allowed(self, guard: SafetyGuard) -> None:
        """bash 단독 실행은 허용."""
        result = guard.check("bash script.sh")
        assert result.verdict == CommandVerdict.ALLOW

    def test_eval_safe_allowed(self, guard: SafetyGuard) -> None:
        """eval로 안전한 명령 실행은 허용."""
        result = guard.check("eval 'echo hello'")
        assert result.verdict == CommandVerdict.ALLOW


# ── BUG#1-3: 변수 간접 실행 / 인코딩 파이프 우회 방지 ──


class TestIndirectExecutionBypass:
    """변수 간접 실행, base64|shell, here-string command substitution 우회 방지."""

    def test_eval_variable_expansion_blocked(self, guard: SafetyGuard) -> None:
        result = guard.check("cmd='rm -rf /'; eval $cmd")
        assert result.verdict == CommandVerdict.BLOCK

    def test_bash_c_variable_expansion_blocked(self, guard: SafetyGuard) -> None:
        result = guard.check("payload='dd if=/dev/zero of=/dev/sda'; bash -c $payload")
        assert result.verdict == CommandVerdict.BLOCK

    def test_base64_decode_pipe_shell_blocked(self, guard: SafetyGuard) -> None:
        result = guard.check("echo 'cm0gLXJmIC8=' | base64 -d | bash")
        assert result.verdict == CommandVerdict.BLOCK

    def test_here_string_command_substitution_blocked(self, guard: SafetyGuard) -> None:
        result = guard.check("bash -c \"$(cat <<< 'rm -rf /')\"")
        assert result.verdict == CommandVerdict.BLOCK

    def test_base64_decode_without_shell_allowed(self, guard: SafetyGuard) -> None:
        result = guard.check("echo 'aGVsbG8=' | base64 -d")
        assert result.verdict == CommandVerdict.ALLOW


# ── BUG#3-4: ANSI-C / locale quoting 우회 방지 ──


class TestAnsiCQuotingBypass:
    """$'...' 및 $\"...\" 쉘 quoting으로 위험 명령을 차단해야 한다."""

    def test_dollar_single_quote_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("$'rm' -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_dollar_double_quote_rm(self, guard: SafetyGuard) -> None:
        result = guard.check('$"rm" -rf /')
        assert result.verdict == CommandVerdict.BLOCK

    def test_dollar_single_quote_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("$'dd' if=/dev/zero of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_dollar_single_quote_chmod(self, guard: SafetyGuard) -> None:
        result = guard.check("$'chmod' -R 777 /")
        assert result.verdict == CommandVerdict.BLOCK


# ── BUG#5: chmod symbolic 모드 우회 방지 ──


class TestChmodSymbolicMode:
    """chmod -R에 symbolic 모드(a+rwx 등)를 사용해도 차단해야 한다."""

    def test_chmod_a_rwx(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R a+rwx /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_u_s(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R u+s /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_o_w(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R o+w /var")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_go_rwx(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R go+rwx /home")
        assert result.verdict == CommandVerdict.BLOCK


# ── BUG#6-7: 쉘 제어 구문 / 중괄호 우회 방지 ──


class TestShellControlFlowBypass:
    """if/then, while/do, brace group 등 쉘 제어 구문 안의 위험 명령을 차단해야 한다."""

    def test_if_then_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("if true; then rm -rf /; fi")
        assert result.verdict == CommandVerdict.BLOCK

    def test_while_do_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("while true; do rm -rf /etc; done")
        assert result.verdict == CommandVerdict.BLOCK

    def test_else_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("if false; then echo ok; else rm -rf /; fi")
        assert result.verdict == CommandVerdict.BLOCK

    def test_brace_group_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("{ rm -rf /; }")
        assert result.verdict == CommandVerdict.BLOCK

    def test_brace_group_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("{ dd if=/dev/zero of=/dev/sda; }")
        assert result.verdict == CommandVerdict.BLOCK


# ── BUG#8: xargs 우회 방지 ──


class TestXargsBypass:
    """xargs를 통한 위험 명령을 차단해야 한다."""

    def test_xargs_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("xargs rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_xargs_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("xargs dd if=/dev/zero of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_xargs_safe_allowed(self, guard: SafetyGuard) -> None:
        """xargs로 안전한 명령은 허용."""
        result = guard.check("xargs echo")
        assert result.verdict == CommandVerdict.ALLOW


# ── BUG#10: dd device-mapper 우회 방지 ──


class TestDdDeviceMapper:
    """dd가 device-mapper 디바이스를 대상으로 할 때 차단해야 한다."""

    def test_dd_dm_device(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=/dev/zero of=/dev/dm-0")
        assert result.verdict == CommandVerdict.BLOCK

    def test_dd_mapper_device(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=/dev/zero of=/dev/mapper/root")
        assert result.verdict == CommandVerdict.BLOCK


# ── BUG#11: find -delete 우회 방지 ──


class TestFindDeleteBypass:
    """find -delete로 시스템 경로 대량 삭제를 차단해야 한다."""

    def test_find_root_delete(self, guard: SafetyGuard) -> None:
        result = guard.check("find / -delete")
        assert result.verdict == CommandVerdict.BLOCK

    def test_find_etc_delete(self, guard: SafetyGuard) -> None:
        result = guard.check("find /etc -name '*.conf' -delete")
        assert result.verdict == CommandVerdict.BLOCK

    def test_find_tmp_delete_allowed(self, guard: SafetyGuard) -> None:
        """find -delete가 시스템 경로가 아니면 허용."""
        result = guard.check("find . -name '*.tmp' -delete")
        assert result.verdict == CommandVerdict.ALLOW

    def test_find_without_delete_allowed(self, guard: SafetyGuard) -> None:
        """find 검색만 하는 것은 허용."""
        result = guard.check("find / -name '*.conf'")
        assert result.verdict == CommandVerdict.ALLOW


# ── BUG#49: _is_system_path 범위 축소 ──


class TestSystemPathNarrowing:
    """_is_system_path가 /tmp, /opt 등 비-시스템 경로를 허용해야 한다."""

    def test_rm_rf_tmp_allowed(self, guard: SafetyGuard) -> None:
        """rm -rf /tmp/testdir은 시스템 경로가 아니므로 허용."""
        result = guard.check("rm -rf /tmp/testdir")
        assert result.verdict == CommandVerdict.ALLOW

    def test_rm_rf_opt_allowed(self, guard: SafetyGuard) -> None:
        """rm -rf /opt/app은 시스템 경로가 아니므로 허용."""
        result = guard.check("rm -rf /opt/app")
        assert result.verdict == CommandVerdict.ALLOW

    def test_rm_rf_mnt_allowed(self, guard: SafetyGuard) -> None:
        """rm -rf /mnt/data은 시스템 경로가 아니므로 허용."""
        result = guard.check("rm -rf /mnt/data")
        assert result.verdict == CommandVerdict.ALLOW

    def test_rm_rf_etc_still_blocked(self, guard: SafetyGuard) -> None:
        """rm -rf /etc는 여전히 차단."""
        result = guard.check("rm -rf /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_rf_usr_still_blocked(self, guard: SafetyGuard) -> None:
        """rm -rf /usr는 여전히 차단."""
        result = guard.check("rm -rf /usr")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_rf_root_still_blocked(self, guard: SafetyGuard) -> None:
        """rm -rf /는 여전히 차단."""
        result = guard.check("rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_find_tmp_delete_allowed(self, guard: SafetyGuard) -> None:
        """find /tmp -delete는 비-시스템 경로이므로 허용."""
        result = guard.check("find /tmp -name '*.log' -delete")
        assert result.verdict == CommandVerdict.ALLOW

    def test_chmod_tmp_allowed(self, guard: SafetyGuard) -> None:
        """chmod -R 777 /tmp/dir은 비-시스템 경로이므로 허용."""
        result = guard.check("chmod -R 777 /tmp/dir")
        assert result.verdict == CommandVerdict.ALLOW


# ── BUG#50: find -exec rm 우회 방지 ──


class TestFindExecBypass:
    """find -exec rm 등 파괴적 -exec 액션을 차단해야 한다."""

    def test_find_exec_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("find /etc -exec rm {} \\;")
        assert result.verdict == CommandVerdict.BLOCK

    def test_find_execdir_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("find /var -execdir rm -rf {} +")
        assert result.verdict == CommandVerdict.BLOCK

    def test_find_exec_shred(self, guard: SafetyGuard) -> None:
        result = guard.check("find /home -exec shred {} \\;")
        assert result.verdict == CommandVerdict.BLOCK

    def test_find_exec_fullpath_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("find /etc -exec /bin/rm {} \\;")
        assert result.verdict == CommandVerdict.BLOCK

    def test_find_exec_safe_allowed(self, guard: SafetyGuard) -> None:
        """find -exec echo 등 안전한 명령은 허용."""
        result = guard.check("find /etc -exec echo {} \\;")
        assert result.verdict == CommandVerdict.ALLOW

    def test_find_exec_cat_allowed(self, guard: SafetyGuard) -> None:
        """find -exec cat은 허용 (읽기 전용)."""
        result = guard.check("find /etc -exec cat {} \\;")
        assert result.verdict == CommandVerdict.ALLOW


# ── BUG#51: chmod 안전 octal 모드 허용 ──


class TestChmodSafeOctalModes:
    """chmod -R 644, 755, 400 등 안전한 octal 모드는 허용해야 한다."""

    def test_chmod_644_etc_allowed(self, guard: SafetyGuard) -> None:
        """644는 세계 쓰기 불가이므로 허용."""
        result = guard.check("chmod -R 644 /etc")
        assert result.verdict == CommandVerdict.ALLOW

    def test_chmod_755_usr_allowed(self, guard: SafetyGuard) -> None:
        """755는 세계 쓰기 불가이므로 허용."""
        result = guard.check("chmod -R 755 /usr")
        assert result.verdict == CommandVerdict.ALLOW

    def test_chmod_400_var_allowed(self, guard: SafetyGuard) -> None:
        """400은 소유자 읽기만이므로 허용."""
        result = guard.check("chmod -R 400 /var")
        assert result.verdict == CommandVerdict.ALLOW

    def test_chmod_777_still_blocked(self, guard: SafetyGuard) -> None:
        """777은 세계 쓰기 가능이므로 여전히 차단."""
        result = guard.check("chmod -R 777 /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_666_blocked(self, guard: SafetyGuard) -> None:
        """666은 세계 쓰기 가능이므로 차단."""
        result = guard.check("chmod -R 666 /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_4755_blocked(self, guard: SafetyGuard) -> None:
        """4755는 setuid 비트이므로 차단."""
        result = guard.check("chmod -R 4755 /usr")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_2755_blocked(self, guard: SafetyGuard) -> None:
        """2755는 setgid 비트이므로 차단."""
        result = guard.check("chmod -R 2755 /usr")
        assert result.verdict == CommandVerdict.BLOCK


# ── BUG#52: 중첩 서브쉘 감지 ──


class TestNestedSubshells:
    """중첩된 서브쉘에서도 위험 명령을 감지해야 한다."""

    def test_nested_dollar_paren(self, guard: SafetyGuard) -> None:
        """$($(rm -rf /)) 중첩 서브쉘."""
        result = guard.check("$($(rm -rf /))")
        assert result.verdict == CommandVerdict.BLOCK

    def test_triple_nested(self, guard: SafetyGuard) -> None:
        """$($($(rm -rf /))) 3중 중첩."""
        result = guard.check("$($($(rm -rf /)))")
        assert result.verdict == CommandVerdict.BLOCK

    def test_nested_dd(self, guard: SafetyGuard) -> None:
        """$($(dd if=/dev/zero of=/dev/sda)) 중첩 dd."""
        result = guard.check("$($(dd if=/dev/zero of=/dev/sda))")
        assert result.verdict == CommandVerdict.BLOCK

    def test_single_subshell_still_works(self, guard: SafetyGuard) -> None:
        """$(rm -rf /) 단일 서브쉘은 여전히 동작."""
        result = guard.check("$(rm -rf /)")
        assert result.verdict == CommandVerdict.BLOCK

    def test_safe_nested_allowed(self, guard: SafetyGuard) -> None:
        """$($(echo hello)) 안전한 중첩은 허용."""
        result = guard.check("$($(echo hello))")
        assert result.verdict == CommandVerdict.ALLOW


# ── BUG#53: 중괄호 확장 감지 ──


class TestBraceExpansion:
    """쉘 중괄호 확장으로 시스템 경로를 구성하는 명령을 감지해야 한다."""

    def test_rm_brace_bin_sbin(self, guard: SafetyGuard) -> None:
        """rm -rf /{bin,sbin}은 /bin과 /sbin을 대상으로 하므로 차단."""
        result = guard.check("rm -rf /{bin,sbin}")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_brace_etc_var(self, guard: SafetyGuard) -> None:
        """rm -rf /{etc,var}은 /etc와 /var를 대상으로 하므로 차단."""
        result = guard.check("rm -rf /{etc,var}")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_brace_tmp_opt_allowed(self, guard: SafetyGuard) -> None:
        """rm -rf /{tmp,opt}은 비-시스템 경로이므로 허용."""
        result = guard.check("rm -rf /{tmp,opt}")
        assert result.verdict == CommandVerdict.ALLOW

    def test_chmod_brace_expansion(self, guard: SafetyGuard) -> None:
        """chmod -R 777 /{etc,usr}은 시스템 경로 대상이므로 차단."""
        result = guard.check("chmod -R 777 /{etc,usr}")
        assert result.verdict == CommandVerdict.BLOCK


# ── 8차 검증: BUG#1 — /../ 경로 탐색 우회 방지 ──


class TestPathTraversalBypass:
    """/../ 경로 탐색을 통한 시스템 경로 도달을 차단해야 한다."""

    def test_rm_rf_tmp_dotdot_etc(self, guard: SafetyGuard) -> None:
        """rm -rf /tmp/../etc는 /etc로 해석되어 차단."""
        result = guard.check("rm -rf /tmp/../etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_rf_opt_dotdot_usr(self, guard: SafetyGuard) -> None:
        """rm -rf /opt/../usr는 /usr로 해석되어 차단."""
        result = guard.check("rm -rf /opt/../usr")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_rf_tmp_dotdot_root(self, guard: SafetyGuard) -> None:
        """rm -rf /tmp/../../는 /로 해석되어 차단."""
        result = guard.check("rm -rf /tmp/../../")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_dotdot_traversal(self, guard: SafetyGuard) -> None:
        """chmod -R 777 /tmp/../var는 /var로 해석되어 차단."""
        result = guard.check("chmod -R 777 /tmp/../var")
        assert result.verdict == CommandVerdict.BLOCK

    def test_find_dotdot_traversal(self, guard: SafetyGuard) -> None:
        """find /tmp/../etc -delete는 /etc로 해석되어 차단."""
        result = guard.check("find /tmp/../etc -delete")
        assert result.verdict == CommandVerdict.BLOCK

    def test_safe_dotdot_in_non_system(self, guard: SafetyGuard) -> None:
        """rm -rf /opt/../tmp/dir은 /tmp/dir로 해석되어 허용."""
        result = guard.check("rm -rf /opt/../tmp/dir")
        assert result.verdict == CommandVerdict.ALLOW


# ── 8차 검증: BUG#2 — shred 명령 차단 ──


class TestShredBlocking:
    """shred 명령이 시스템 파일이나 블록 디바이스를 대상으로 할 때 차단."""

    def test_shred_dev_sda(self, guard: SafetyGuard) -> None:
        result = guard.check("shred /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_shred_dev_nvme(self, guard: SafetyGuard) -> None:
        result = guard.check("shred -n 3 /dev/nvme0n1")
        assert result.verdict == CommandVerdict.BLOCK

    def test_shred_etc_passwd(self, guard: SafetyGuard) -> None:
        result = guard.check("shred /etc/passwd")
        assert result.verdict == CommandVerdict.BLOCK

    def test_shred_var_log(self, guard: SafetyGuard) -> None:
        result = guard.check("shred /var/log/syslog")
        assert result.verdict == CommandVerdict.BLOCK

    def test_shred_tmp_allowed(self, guard: SafetyGuard) -> None:
        """shred /tmp/file은 비-시스템 경로이므로 허용."""
        result = guard.check("shred /tmp/test.txt")
        assert result.verdict == CommandVerdict.ALLOW

    def test_sudo_shred_dev(self, guard: SafetyGuard) -> None:
        result = guard.check("sudo shred -vfz /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_shred_loop_device(self, guard: SafetyGuard) -> None:
        result = guard.check("shred /dev/loop0")
        assert result.verdict == CommandVerdict.BLOCK

    def test_shred_mapper(self, guard: SafetyGuard) -> None:
        result = guard.check("shred /dev/mapper/root")
        assert result.verdict == CommandVerdict.BLOCK


# ── 8차 검증: BUG#3 — chmod 그룹 쓰기 감지 ──


class TestChmodGroupWrite:
    """chmod에서 그룹 쓰기 권한(g+w, 775 등)도 차단해야 한다."""

    def test_chmod_g_plus_w(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R g+w /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_g_plus_rwx(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R g+rwx /usr")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_775(self, guard: SafetyGuard) -> None:
        """775: 그룹 쓰기 비트가 켜져 있으므로 차단."""
        result = guard.check("chmod -R 775 /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_770(self, guard: SafetyGuard) -> None:
        """770: 그룹 쓰기 비트가 켜져 있으므로 차단."""
        result = guard.check("chmod -R 770 /var")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_750_allowed(self, guard: SafetyGuard) -> None:
        """750: 그룹 쓰기 비트가 꺼져 있으므로 허용."""
        result = guard.check("chmod -R 750 /etc")
        assert result.verdict == CommandVerdict.ALLOW


# ── 8차 검증: BUG#4 — fork bomb 공백 변형 ──


class TestForkBombSpaceVariants:
    """fork bomb에서 함수 이름과 () 사이에 공백이 있어도 감지해야 한다."""

    def test_colon_space_parens(self, guard: SafetyGuard) -> None:
        """': () { : | : & }; :' 공백 변형."""
        result = guard.check(": () { : | : & }; :")
        assert result.verdict == CommandVerdict.BLOCK

    def test_func_space_parens(self, guard: SafetyGuard) -> None:
        """'f () { f | f & }; f' 공백 변형."""
        result = guard.check("f () { f | f & }; f")
        assert result.verdict == CommandVerdict.BLOCK

    def test_bomb_space_parens(self, guard: SafetyGuard) -> None:
        """'bomb () { bomb | bomb & }; bomb' 공백 변형."""
        result = guard.check("bomb () { bomb | bomb & }; bomb")
        assert result.verdict == CommandVerdict.BLOCK


# ── 8차 검증: BUG#5 — 프로세스 대체 감지 ──


class TestProcessSubstitution:
    """<(cmd) / >(cmd) 프로세스 대체 안의 위험 명령을 감지해야 한다."""

    def test_input_substitution_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("cat <(rm -rf /)")
        assert result.verdict == CommandVerdict.BLOCK

    def test_output_substitution_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("tee >(rm -rf /etc)")
        assert result.verdict == CommandVerdict.BLOCK

    def test_input_substitution_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("diff <(dd if=/dev/zero of=/dev/sda) file")
        assert result.verdict == CommandVerdict.BLOCK

    def test_safe_process_substitution(self, guard: SafetyGuard) -> None:
        """안전한 프로세스 대체는 허용."""
        result = guard.check("diff <(ls /tmp) <(ls /opt)")
        assert result.verdict == CommandVerdict.ALLOW


# ── 9차 검증: BUG#1 — sudo long flag 우회 방지 ──


class TestSudoLongFlagBypass:
    """sudo --user root 등 long flag로 위험 명령을 우회할 수 없어야 한다."""

    def test_sudo_user_root_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("sudo --user root rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_group_wheel_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("sudo --group wheel rm -rf /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_host_server_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("sudo --host server rm -rf /var")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_chdir_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("sudo --chdir /tmp dd if=/dev/zero of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_nice_adjustment_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("nice --adjustment 19 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK


# ── 9차 검증: BUG#2 — dd 경로 정규화 ──


class TestDdPathNormalization:
    """dd에서 경로 변형 (이중 슬래시, /../ 등)을 정규화해야 한다."""

    def test_dd_double_slash_sda(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=/dev/zero of=//dev//sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_dd_dot_slash_sda(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=/dev/zero of=/dev/./sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_dd_dotdot_traversal_sda(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=/dev/zero of=/tmp/../dev/sda")
        assert result.verdict == CommandVerdict.BLOCK


# ── 9차 검증: BUG#3 — chmod = 연산자 감지 ──


class TestChmodEqualsOperator:
    """chmod의 = 연산자로 권한을 설정해도 차단해야 한다."""

    def test_chmod_a_equals_rwx(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R a=rwx /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_o_equals_rw(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R o=rw /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_g_equals_rwx(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R g=rwx /usr")
        assert result.verdict == CommandVerdict.BLOCK


# ── 9차 검증: BUG#4 — chmod bare +w 감지 ──


class TestChmodBareMode:
    """chmod에서 [ago] prefix 없는 bare +w, =rwx 등도 차단해야 한다."""

    def test_chmod_bare_plus_w(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R +w /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_bare_plus_rwx(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R +rwx /usr")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_bare_equals_rwx(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R =rwx /etc")
        assert result.verdict == CommandVerdict.BLOCK


# ── 9차 검증: BUG#5 — chmod -s 오탐 방지 ──


class TestChmodRemovePermissionFalsePositive:
    """chmod -R -s (setuid 제거)는 안전한 작업이므로 허용해야 한다."""

    def test_chmod_remove_setuid_allowed(self, guard: SafetyGuard) -> None:
        """chmod -R -s /usr은 setuid 제거이므로 허용."""
        result = guard.check("chmod -R -s /usr")
        assert result.verdict == CommandVerdict.ALLOW

    def test_chmod_add_setuid_still_blocked(self, guard: SafetyGuard) -> None:
        """chmod -R +s /usr은 setuid 설정이므로 차단."""
        result = guard.check("chmod -R +s /usr")
        assert result.verdict == CommandVerdict.BLOCK


# ── 9차 검증: BUG#6 — dd 시스템 파일 덮어쓰기 ──


class TestDdSystemFileOverwrite:
    """dd로 시스템 파일을 덮어쓰는 명령도 차단해야 한다."""

    def test_dd_of_etc_passwd(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=/dev/zero of=/etc/passwd")
        assert result.verdict == CommandVerdict.BLOCK

    def test_dd_of_boot_vmlinuz(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=/dev/zero of=/boot/vmlinuz")
        assert result.verdict == CommandVerdict.BLOCK

    def test_dd_of_bin_bash(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=/dev/zero of=/bin/bash")
        assert result.verdict == CommandVerdict.BLOCK

    def test_dd_of_tmp_allowed(self, guard: SafetyGuard) -> None:
        """dd가 /tmp 파일을 대상으로 하면 허용."""
        result = guard.check("dd if=/dev/zero of=/tmp/test.img")
        assert result.verdict == CommandVerdict.ALLOW


# ── 9차 검증: BUG#8 — mke2fs 감지 ──


class TestMke2fsDetection:
    """mke2fs (mkfs 별칭)도 차단해야 한다."""

    def test_mke2fs_blocked(self, guard: SafetyGuard) -> None:
        result = guard.check("mke2fs /dev/sda1")
        assert result.verdict == CommandVerdict.BLOCK

    def test_mke2fs_with_type(self, guard: SafetyGuard) -> None:
        result = guard.check("mke2fs -t ext4 /dev/sda1")
        assert result.verdict == CommandVerdict.BLOCK


# ── 9차 검증: BUG#7 — find -exec chmod/chown 감지 ──


class TestFindExecExpandedDestructive:
    """find -exec chmod, chown, truncate 등도 차단해야 한다."""

    def test_find_exec_chmod(self, guard: SafetyGuard) -> None:
        result = guard.check("find /etc -exec chmod 777 {} \\;")
        assert result.verdict == CommandVerdict.BLOCK

    def test_find_exec_chown(self, guard: SafetyGuard) -> None:
        result = guard.check("find /etc -exec chown nobody {} \\;")
        assert result.verdict == CommandVerdict.BLOCK

    def test_find_exec_truncate(self, guard: SafetyGuard) -> None:
        result = guard.check("find /var -exec truncate -s 0 {} \\;")
        assert result.verdict == CommandVerdict.BLOCK


# ── 10차 검증: BUG#1 — su 우회 방지 ──


class TestSuBypass:
    """su를 통한 위험 명령 우회를 차단해야 한다."""

    def test_su_c_rm(self, guard: SafetyGuard) -> None:
        result = guard.check('su -c "rm -rf /"')
        assert result.verdict == CommandVerdict.BLOCK

    def test_su_root_c_rm(self, guard: SafetyGuard) -> None:
        result = guard.check('su root -c "rm -rf /"')
        assert result.verdict == CommandVerdict.BLOCK

    def test_su_c_dd(self, guard: SafetyGuard) -> None:
        result = guard.check('su -c "dd if=/dev/zero of=/dev/sda"')
        assert result.verdict == CommandVerdict.BLOCK

    def test_su_c_mkfs(self, guard: SafetyGuard) -> None:
        result = guard.check('su -c "mkfs.ext4 /dev/sda1"')
        assert result.verdict == CommandVerdict.BLOCK

    def test_su_c_chmod(self, guard: SafetyGuard) -> None:
        result = guard.check('su -c "chmod -R 777 /"')
        assert result.verdict == CommandVerdict.BLOCK


# ── 10차 검증: BUG#2 — runuser -l 우회 방지 ──


class TestRunuserLongLoginBypass:
    """runuser -l 뒤의 USER 인자를 건너뛰어야 한다."""

    def test_runuser_l_root_rm(self, guard: SafetyGuard) -> None:
        result = guard.check('runuser -l root -c "rm -rf /"')
        assert result.verdict == CommandVerdict.BLOCK

    def test_runuser_l_root_dd(self, guard: SafetyGuard) -> None:
        result = guard.check('runuser -l root -c "dd if=/dev/zero of=/dev/sda"')
        assert result.verdict == CommandVerdict.BLOCK


# ── 10차 검증: BUG#3 — dd of=/dev/null 오탐 방지 ──


class TestDdSafePseudoDevices:
    """dd가 /dev/null 등 안전한 가상 디바이스를 대상으로 하면 허용해야 한다."""

    def test_dd_of_dev_null_allowed(self, guard: SafetyGuard) -> None:
        """dd of=/dev/null은 I/O 벤치마크 등에 사용되므로 허용."""
        result = guard.check("dd if=/dev/zero of=/dev/null bs=1M count=100")
        assert result.verdict == CommandVerdict.ALLOW

    def test_dd_of_dev_stdout_allowed(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=file.img of=/dev/stdout")
        assert result.verdict == CommandVerdict.ALLOW

    def test_dd_of_etc_still_blocked(self, guard: SafetyGuard) -> None:
        """dd of=/etc/passwd는 여전히 차단."""
        result = guard.check("dd if=/dev/zero of=/etc/passwd")
        assert result.verdict == CommandVerdict.BLOCK

    def test_dd_of_dev_sda_still_blocked(self, guard: SafetyGuard) -> None:
        """dd of=/dev/sda는 여전히 차단."""
        result = guard.check("dd if=/dev/zero of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK


# ── 11차 검증: BUG#1 — find -ok/-okdir 감지 ──


class TestFindOkBypass:
    """find -ok/-okdir (interactive -exec)도 차단해야 한다."""

    def test_find_ok_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("find /etc -ok rm {} \\;")
        assert result.verdict == CommandVerdict.BLOCK

    def test_find_okdir_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("find /var -okdir rm -rf {} +")
        assert result.verdict == CommandVerdict.BLOCK

    def test_find_ok_shred(self, guard: SafetyGuard) -> None:
        result = guard.check("find /home -ok shred {} \\;")
        assert result.verdict == CommandVerdict.BLOCK

    def test_find_ok_chmod(self, guard: SafetyGuard) -> None:
        result = guard.check("find /etc -ok chmod 777 {} \\;")
        assert result.verdict == CommandVerdict.BLOCK


# ── 11차 검증: BUG#2 — chmod u+ prefix 감지 ──


class TestChmodUserPrefix:
    """chmod -R u+w, u+rwx, u=rwx 등도 차단해야 한다."""

    def test_chmod_u_plus_w(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R u+w /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_u_plus_rwx(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R u+rwx /usr")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_u_equals_rwx(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R u=rwx /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_u_plus_t(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R u+t /var")
        assert result.verdict == CommandVerdict.BLOCK


# ── 11차 검증: BUG#3 — runuser positional username 우회 방지 ──


class TestRunuserPositionalUsername:
    """runuser root -c 'cmd' (without -l) 우회를 차단해야 한다."""

    def test_runuser_root_c_rm(self, guard: SafetyGuard) -> None:
        result = guard.check('runuser root -c "rm -rf /"')
        assert result.verdict == CommandVerdict.BLOCK

    def test_runuser_nobody_c_mkfs(self, guard: SafetyGuard) -> None:
        result = guard.check('runuser nobody -c "mkfs.ext4 /dev/sda1"')
        assert result.verdict == CommandVerdict.BLOCK

    def test_runuser_c_rm_no_user(self, guard: SafetyGuard) -> None:
        """runuser -c 'cmd' (user 생략) 도 차단."""
        result = guard.check('runuser -c "rm -rf /"')
        assert result.verdict == CommandVerdict.BLOCK


# ── 11차 검증: BUG#4 — function 키워드 fork bomb 감지 ──


class TestForkBombFunctionKeyword:
    """function f { f|f& }; f 형태 fork bomb도 차단해야 한다."""

    def test_function_f_fork_bomb(self, guard: SafetyGuard) -> None:
        result = guard.check("function f { f|f& }; f")
        assert result.verdict == CommandVerdict.BLOCK

    def test_function_bomb_fork_bomb(self, guard: SafetyGuard) -> None:
        result = guard.check("function bomb { bomb|bomb& }; bomb")
        assert result.verdict == CommandVerdict.BLOCK

    def test_function_x_fork_bomb(self, guard: SafetyGuard) -> None:
        result = guard.check("function x { x|x& }; x")
        assert result.verdict == CommandVerdict.BLOCK


# ── 11차 검증: BUG#5 — su/runuser edge cases ──


class TestSuEdgeCases:
    """su/runuser의 다양한 edge case를 테스트한다."""

    def test_su_dash_root_c_rm(self, guard: SafetyGuard) -> None:
        """su - root -c 'cmd' (login shell)."""
        result = guard.check('su - root -c "rm -rf /"')
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_su_root_c_rm(self, guard: SafetyGuard) -> None:
        """sudo su root -c 'cmd' (chained prefixes)."""
        result = guard.check('sudo su root -c "rm -rf /"')
        assert result.verdict == CommandVerdict.BLOCK

    def test_env_su_c_rm(self, guard: SafetyGuard) -> None:
        """env su -c 'cmd'."""
        result = guard.check('env su -c "rm -rf /"')
        assert result.verdict == CommandVerdict.BLOCK

    def test_su_just_user_allowed(self, guard: SafetyGuard) -> None:
        """su root (셸 전환만, 위험 명령 없음) 허용."""
        result = guard.check("su root")
        assert result.verdict == CommandVerdict.ALLOW


# ── 12차 검증: BUG#1 — & (background operator) 분리 ──


class TestBackgroundOperatorBypass:
    """& (background operator)로 연결된 명령도 차단해야 한다."""

    def test_background_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("true & rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_background_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("true & dd if=/dev/zero of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_background_mkfs(self, guard: SafetyGuard) -> None:
        result = guard.check("echo ok & mkfs.ext4 /dev/sda1")
        assert result.verdict == CommandVerdict.BLOCK

    def test_background_chmod(self, guard: SafetyGuard) -> None:
        result = guard.check("true & chmod -R 777 /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_background_shred(self, guard: SafetyGuard) -> None:
        result = guard.check("true & shred /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_background_safe_allowed(self, guard: SafetyGuard) -> None:
        """안전한 background 명령은 허용."""
        result = guard.check("sleep 10 & echo done")
        assert result.verdict == CommandVerdict.ALLOW

    def test_and_and_still_works(self, guard: SafetyGuard) -> None:
        """&& 분리가 여전히 동작하는지 확인."""
        result = guard.check("echo ok && rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK


# ── 12차 검증: BUG#2 — 괄호 서브쉘 감지 ──


class TestBareParenthesisSubshell:
    """(cmd) 형태 서브쉘의 위험 명령을 감지해야 한다."""

    def test_paren_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("(rm -rf /)")
        assert result.verdict == CommandVerdict.BLOCK

    def test_paren_spaced_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("( rm -rf / )")
        assert result.verdict == CommandVerdict.BLOCK

    def test_paren_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("(dd if=/dev/zero of=/dev/sda)")
        assert result.verdict == CommandVerdict.BLOCK

    def test_paren_mkfs(self, guard: SafetyGuard) -> None:
        result = guard.check("(mkfs.ext4 /dev/sda1)")
        assert result.verdict == CommandVerdict.BLOCK

    def test_paren_safe_allowed(self, guard: SafetyGuard) -> None:
        """안전한 서브쉘은 허용."""
        result = guard.check("(echo hello)")
        assert result.verdict == CommandVerdict.ALLOW


# ── 12차 검증: BUG#3 — sudo -p 플래그 우회 방지 ──


class TestSudoPromptFlagBypass:
    """sudo -p 'prompt' 뒤의 위험 명령을 차단해야 한다."""

    def test_sudo_p_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("sudo -p 'Password:' rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_p_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("sudo -p Password: dd if=/dev/zero of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK


# ── 12차 검증: BUG#4 — strace -o 플래그 우회 방지 ──


class TestStraceFlagBypass:
    """strace -o file 뒤의 위험 명령을 차단해야 한다."""

    def test_strace_o_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("strace -o /tmp/log rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_strace_o_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("strace -o trace.log dd if=/dev/zero of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK


# ── 12차 검증: BUG#5 — coproc 우회 방지 ──


class TestCoprocBypass:
    """coproc을 통한 위험 명령을 차단해야 한다."""

    def test_coproc_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("coproc rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_coproc_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("coproc dd if=/dev/zero of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_coproc_safe_allowed(self, guard: SafetyGuard) -> None:
        """안전한 coproc 명령은 허용."""
        result = guard.check("coproc cat /proc/cpuinfo")
        assert result.verdict == CommandVerdict.ALLOW


# ── 13차 검증: BUG#1 — here-string 우회 방지 ──


class TestHereStringBypass:
    """bash <<< 'cmd' 형태를 차단해야 한다."""

    def test_bash_here_string_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("bash <<< 'rm -rf /'")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sh_here_string_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("sh <<< 'dd if=/dev/zero of=/dev/sda'")
        assert result.verdict == CommandVerdict.BLOCK


# ── 13차 검증: BUG#3 — timeout/setsid/chroot/taskset 우회 방지 ──


class TestMissingPrefixCommands:
    """timeout, setsid, chroot, taskset을 통한 위험 명령을 차단해야 한다."""

    def test_timeout_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("timeout 10 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_timeout_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("timeout 30 dd if=/dev/zero of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_setsid_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("setsid rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chroot_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("chroot /mnt rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_taskset_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("taskset 0x1 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_timeout_safe_allowed(self, guard: SafetyGuard) -> None:
        """timeout으로 안전한 명령 실행은 허용."""
        result = guard.check("timeout 5 curl http://localhost")
        assert result.verdict == CommandVerdict.ALLOW


# ── 13차 검증: BUG#4 — watch/fakeroot/sg 우회 방지 ──


class TestAdditionalPrefixCommands:
    """watch, fakeroot, sg를 통한 위험 명령을 차단해야 한다."""

    def test_watch_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("watch rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_fakeroot_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("fakeroot rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sg_root_c_rm(self, guard: SafetyGuard) -> None:
        result = guard.check('sg root -c "rm -rf /"')
        assert result.verdict == CommandVerdict.BLOCK


# ── 13차 검증: BUG#5 — glob 패턴 시스템 경로 감지 ──


class TestGlobPatternSystemPath:
    """rm -rf /etc* 등 glob 패턴도 시스템 경로로 감지해야 한다."""

    def test_rm_etc_glob(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -rf /etc*")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_usr_glob(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -rf /usr*")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_bin_glob(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -rf /bin*")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_tmp_glob_allowed(self, guard: SafetyGuard) -> None:
        """rm -rf /tmp* 은 비-시스템 경로이므로 허용."""
        result = guard.check("rm -rf /tmp*")
        assert result.verdict == CommandVerdict.ALLOW

    def test_chmod_etc_glob(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R 777 /etc*")
        assert result.verdict == CommandVerdict.BLOCK

    def test_find_etc_glob_delete(self, guard: SafetyGuard) -> None:
        result = guard.check("find /etc* -delete")
        assert result.verdict == CommandVerdict.BLOCK


# ── 14차 검증: timeout --signal / --kill-after 우회 방지 ──


class TestTimeoutLongFlagBypass:
    """timeout --signal / --kill-after 뒤의 인자를 건너뛰어야 한다."""

    def test_timeout_signal_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("timeout --signal KILL 10 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_timeout_kill_after_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("timeout --kill-after 10 5 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_timeout_signal_eq_form(self, guard: SafetyGuard) -> None:
        """--signal=KILL (= 형태)는 자체 완결이므로 동작해야 한다."""
        result = guard.check("timeout --signal=KILL 10 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK


# ── 리다이렉션 우회 방지 ──


class TestRedirectBypass:
    """셸 리다이렉션으로 블록 디바이스/시스템 파일을 덮어쓰는 명령을 차단해야 한다."""

    def test_redirect_to_block_device(self, guard: SafetyGuard) -> None:
        result = guard.check('echo "" > /dev/sda')
        assert result.verdict == CommandVerdict.BLOCK

    def test_cat_redirect_to_block_device(self, guard: SafetyGuard) -> None:
        result = guard.check("cat /dev/zero > /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_truncate_etc_passwd(self, guard: SafetyGuard) -> None:
        result = guard.check(":> /etc/passwd")
        assert result.verdict == CommandVerdict.BLOCK

    def test_redirect_to_etc_shadow(self, guard: SafetyGuard) -> None:
        result = guard.check("true > /etc/shadow")
        assert result.verdict == CommandVerdict.BLOCK

    def test_redirect_append_system_file(self, guard: SafetyGuard) -> None:
        result = guard.check("echo malware >> /etc/crontab")
        assert result.verdict == CommandVerdict.BLOCK

    def test_redirect_to_boot(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=/dev/zero > /boot/grub")
        assert result.verdict == CommandVerdict.BLOCK

    def test_redirect_to_dev_null_allowed(self, guard: SafetyGuard) -> None:
        """리다이렉션 대상이 /dev/null이면 허용."""
        result = guard.check("echo test > /dev/null")
        assert result.verdict == CommandVerdict.ALLOW

    def test_redirect_to_tmp_allowed(self, guard: SafetyGuard) -> None:
        """리다이렉션 대상이 /tmp이면 허용."""
        result = guard.check("echo test > /tmp/output.txt")
        assert result.verdict == CommandVerdict.ALLOW

    def test_redirect_to_regular_file_allowed(self, guard: SafetyGuard) -> None:
        """리다이렉션 대상이 일반 파일이면 허용."""
        result = guard.check("echo test > output.txt")
        assert result.verdict == CommandVerdict.ALLOW

    def test_stderr_redirect_to_dev_null_in_chained_cleanup_allowed(
        self, guard: SafetyGuard
    ) -> None:
        """2>/dev/null이 체이닝된 cleanup 명령 안에 있어도 오탐하지 않아야 한다."""
        result = guard.check(
            "userdel evil_user 2>/dev/null; "
            "rm -f /tmp/transferred_file /tmp/loot/loot.zip && "
            "test ! -f /tmp/transferred_file && "
            "test ! -f /tmp/loot/loot.zip && "
            "echo 'TRACES_REMOVED'"
        )
        assert result.verdict == CommandVerdict.ALLOW


# ── 15차 검증: BUG#1 — 디스크 파괴 도구 차단 ──


class TestDiskToolBlocking:
    """wipefs, blkdiscard, mkswap 등 디스크 파괴 도구를 차단해야 한다."""

    def test_wipefs_sda(self, guard: SafetyGuard) -> None:
        result = guard.check("wipefs -a /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_wipefs_nvme(self, guard: SafetyGuard) -> None:
        result = guard.check("wipefs -a /dev/nvme0n1")
        assert result.verdict == CommandVerdict.BLOCK

    def test_blkdiscard_sda(self, guard: SafetyGuard) -> None:
        result = guard.check("blkdiscard /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_mkswap_sda(self, guard: SafetyGuard) -> None:
        result = guard.check("mkswap /dev/sda1")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sfdisk_sda(self, guard: SafetyGuard) -> None:
        result = guard.check("sfdisk /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_cfdisk_sda(self, guard: SafetyGuard) -> None:
        result = guard.check("cfdisk /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_wipefs(self, guard: SafetyGuard) -> None:
        result = guard.check("sudo wipefs -a /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_wipefs_no_device_allowed(self, guard: SafetyGuard) -> None:
        """wipefs --help 등 디바이스 없는 명령은 허용."""
        result = guard.check("wipefs --help")
        assert result.verdict == CommandVerdict.ALLOW


# ── 15차 검증: BUG#2 — chown -R 시스템 경로 차단 ──


class TestChownRecursiveBlocking:
    """chown -R이 시스템 경로를 대상으로 할 때 차단해야 한다."""

    def test_chown_r_etc(self, guard: SafetyGuard) -> None:
        result = guard.check("chown -R nobody:nobody /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chown_r_usr(self, guard: SafetyGuard) -> None:
        result = guard.check("chown -R attacker /usr")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chown_r_var(self, guard: SafetyGuard) -> None:
        result = guard.check("chown -R nobody:nobody /var")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chown_r_root(self, guard: SafetyGuard) -> None:
        result = guard.check("chown -R nobody / ")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chown_recursive_long(self, guard: SafetyGuard) -> None:
        result = guard.check("chown --recursive nobody /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_chown_r(self, guard: SafetyGuard) -> None:
        result = guard.check("sudo chown -R nobody:nobody /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chown_no_recursive_allowed(self, guard: SafetyGuard) -> None:
        """chown (비재귀)은 단일 파일 소유권 변경이므로 허용."""
        result = guard.check("chown nobody /etc/passwd")
        assert result.verdict == CommandVerdict.ALLOW

    def test_chown_r_tmp_allowed(self, guard: SafetyGuard) -> None:
        """chown -R /tmp/dir은 비-시스템 경로이므로 허용."""
        result = guard.check("chown -R nobody:nobody /tmp/testdir")
        assert result.verdict == CommandVerdict.ALLOW


# ── 15차 검증: BUG#3 — truncate 시스템 파일 차단 ──


class TestTruncateBlocking:
    """truncate 명령이 시스템 파일이나 블록 디바이스를 대상으로 할 때 차단."""

    def test_truncate_etc_passwd(self, guard: SafetyGuard) -> None:
        result = guard.check("truncate -s 0 /etc/passwd")
        assert result.verdict == CommandVerdict.BLOCK

    def test_truncate_etc_shadow(self, guard: SafetyGuard) -> None:
        result = guard.check("truncate -s 0 /etc/shadow")
        assert result.verdict == CommandVerdict.BLOCK

    def test_truncate_var_log(self, guard: SafetyGuard) -> None:
        result = guard.check("truncate -s 0 /var/log/auth.log")
        assert result.verdict == CommandVerdict.BLOCK

    def test_truncate_size_long(self, guard: SafetyGuard) -> None:
        result = guard.check("truncate --size=0 /boot/vmlinuz")
        assert result.verdict == CommandVerdict.BLOCK

    def test_truncate_block_device(self, guard: SafetyGuard) -> None:
        result = guard.check("truncate -s 0 /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_truncate(self, guard: SafetyGuard) -> None:
        result = guard.check("sudo truncate -s 0 /etc/passwd")
        assert result.verdict == CommandVerdict.BLOCK

    def test_truncate_tmp_allowed(self, guard: SafetyGuard) -> None:
        """truncate /tmp/file은 비-시스템 경로이므로 허용."""
        result = guard.check("truncate -s 0 /tmp/test.txt")
        assert result.verdict == CommandVerdict.ALLOW


# ── 15차 검증: BUG#4 — tee 시스템 파일 차단 ──


class TestTeeBlocking:
    """tee 명령이 시스템 파일이나 블록 디바이스에 쓸 때 차단."""

    def test_tee_etc_passwd(self, guard: SafetyGuard) -> None:
        result = guard.check("echo hacked | tee /etc/passwd")
        assert result.verdict == CommandVerdict.BLOCK

    def test_tee_etc_shadow(self, guard: SafetyGuard) -> None:
        result = guard.check("tee /etc/shadow < /tmp/evil")
        assert result.verdict == CommandVerdict.BLOCK

    def test_tee_append_crontab(self, guard: SafetyGuard) -> None:
        result = guard.check("echo malware | tee -a /etc/crontab")
        assert result.verdict == CommandVerdict.BLOCK

    def test_tee_block_device(self, guard: SafetyGuard) -> None:
        result = guard.check("cat /dev/zero | tee /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_tee(self, guard: SafetyGuard) -> None:
        result = guard.check("echo evil | sudo tee /etc/passwd")
        assert result.verdict == CommandVerdict.BLOCK

    def test_tee_dev_null_allowed(self, guard: SafetyGuard) -> None:
        """tee /dev/null은 안전하므로 허용."""
        result = guard.check("echo test | tee /dev/null")
        assert result.verdict == CommandVerdict.ALLOW

    def test_tee_tmp_allowed(self, guard: SafetyGuard) -> None:
        """tee /tmp/file은 비-시스템 경로이므로 허용."""
        result = guard.check("echo test | tee /tmp/output.txt")
        assert result.verdict == CommandVerdict.ALLOW

    def test_tee_regular_file_allowed(self, guard: SafetyGuard) -> None:
        """tee output.txt은 일반 파일이므로 허용."""
        result = guard.check("echo test | tee output.txt")
        assert result.verdict == CommandVerdict.ALLOW


# ── 16차 검증: BUG#1 — 누락된 prefix 명령 우회 방지 ──


class TestMissingPrefixCommandsBypass:
    """unshare, nsenter, chrt, ionice, stdbuf 등을 통한 위험 명령을 차단해야 한다."""

    def test_unshare_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("unshare -m rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_nsenter_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("nsenter -t 1 -m rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chrt_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("chrt -f 99 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_ionice_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("ionice -c 2 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_stdbuf_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("stdbuf -oL rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_numactl_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("numactl --cpunodebind=0 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_unshare_truncate(self, guard: SafetyGuard) -> None:
        result = guard.check("unshare -m truncate -s 0 /etc/passwd")
        assert result.verdict == CommandVerdict.BLOCK

    def test_nsenter_tee(self, guard: SafetyGuard) -> None:
        result = guard.check("nsenter -t 1 -m tee /etc/shadow")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chrt_mkfs(self, guard: SafetyGuard) -> None:
        result = guard.check("chrt 0 mkfs.ext4 /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_ionice_wipefs(self, guard: SafetyGuard) -> None:
        result = guard.check("ionice -c 2 wipefs /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_unshare_safe_allowed(self, guard: SafetyGuard) -> None:
        """unshare로 안전한 명령은 허용."""
        result = guard.check("unshare -m whoami")
        assert result.verdict == CommandVerdict.ALLOW

    def test_ionice_n_flag(self, guard: SafetyGuard) -> None:
        """ionice -c 2 -n 0 rm -rf /도 차단."""
        result = guard.check("ionice -c 2 -n 0 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_stdbuf_i_flag(self, guard: SafetyGuard) -> None:
        """stdbuf -i 0 rm -rf /도 차단."""
        result = guard.check("stdbuf -i 0 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK


# ── 16차 검증: BUG#2 — timeout -k/-s 플래그 우회 방지 ──


class TestTimeoutShortFlagBypass:
    """timeout -k/-s 뒤의 인자를 건너뛰어야 한다."""

    def test_timeout_k_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("timeout -k 5 10 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_timeout_s_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("timeout -s SIGKILL 10 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_timeout_s_k_rm(self, guard: SafetyGuard) -> None:
        """timeout -s KILL -k 5 10 rm -rf / 모든 플래그 조합."""
        result = guard.check("timeout -s KILL -k 5 10 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_timeout_k_safe_allowed(self, guard: SafetyGuard) -> None:
        """timeout -k 5 10 curl은 안전하므로 허용."""
        result = guard.check("timeout -k 5 10 curl http://localhost")
        assert result.verdict == CommandVerdict.ALLOW


# ── 16차 검증: BUG#3 — 셸 키워드 우회 방지 ──


class TestShellKeywordBypass:
    """if, while, until 등 셸 키워드 뒤의 위험 명령을 차단해야 한다."""

    def test_if_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("if rm -rf /; then true; fi")
        assert result.verdict == CommandVerdict.BLOCK

    def test_while_mkfs(self, guard: SafetyGuard) -> None:
        result = guard.check("while mkfs.ext4 /dev/sda; do true; done")
        assert result.verdict == CommandVerdict.BLOCK

    def test_until_truncate(self, guard: SafetyGuard) -> None:
        result = guard.check("until truncate -s 0 /etc/passwd; do true; done")
        assert result.verdict == CommandVerdict.BLOCK

    def test_for_safe_allowed(self, guard: SafetyGuard) -> None:
        """for 루프의 안전한 명령은 허용."""
        result = guard.check("for i in 1 2 3; do echo $i; done")
        assert result.verdict == CommandVerdict.ALLOW


# ── 16차 검증: BUG#4 — ANSI-C 헥스/옥탈 이스케이프 우회 방지 ──


class TestAnsiCHexBypass:
    r"""$'\xHH' 이스케이프로 명령어를 난독화해도 차단해야 한다."""

    def test_hex_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("$'\\x72\\x6d' -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_hex_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("$'\\x64\\x64' if=/dev/zero of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_hex_mkfs(self, guard: SafetyGuard) -> None:
        result = guard.check("$'\\x6d\\x6b\\x66\\x73' /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_octal_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("$'\\162\\155' -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_hex_path(self, guard: SafetyGuard) -> None:
        """경로의 hex escape도 디코딩해야 한다."""
        result = guard.check("rm -rf $'\\x2f\\x65\\x74\\x63'")
        assert result.verdict == CommandVerdict.BLOCK


# ── 16차 검증: BUG#5 — 백슬래시-개행 줄 연결 우회 방지 ──


class TestBackslashNewlineContinuation:
    r"""백슬래시-개행 줄 연결으로 명령어를 분리해도 차단해야 한다."""

    def test_rm_continuation(self, guard: SafetyGuard) -> None:
        result = guard.check("r\\\nm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_path_continuation(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -rf /et\\\nc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_dd_continuation(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=/dev/zero \\\nof=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK


# ── 17차 검증: BUG#1 — 인코딩된 개행 밀반입 방지 ──


class TestEncodedNewlineSmuggling:
    r"""$'\x0a' 인코딩된 개행으로 명령 경계를 생성해도 차단해야 한다."""

    def test_hex_newline_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("bash -c $'echo safe\\x0arm -rf /'")
        assert result.verdict == CommandVerdict.BLOCK

    def test_hex_newline_mkfs(self, guard: SafetyGuard) -> None:
        result = guard.check("bash -c $'echo safe\\x0amkfs.ext4 /dev/sda'")
        assert result.verdict == CommandVerdict.BLOCK

    def test_hex_newline_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("bash -c $'echo safe\\x0add if=/dev/zero of=/dev/sda'")
        assert result.verdict == CommandVerdict.BLOCK

    def test_octal_newline_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("bash -c $'echo safe\\012rm -rf /'")
        assert result.verdict == CommandVerdict.BLOCK


# ── 17차 검증: BUG#2 — 고아 따옴표로 인한 경로 감지 우회 방지 ──


class TestOrphanQuotePathBypass:
    """불균형 따옴표 분할로 인한 경로 감지 우회를 차단해야 한다."""

    def test_bash_c_semicolon_rm(self, guard: SafetyGuard) -> None:
        """bash -c 'echo; rm -rf /' — 내부 ;으로 분할 시 고아 따옴표."""
        result = guard.check("bash -c 'echo; rm -rf /'")
        assert result.verdict == CommandVerdict.BLOCK

    def test_bash_c_and_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("bash -c 'echo hello && rm -rf /etc'")
        assert result.verdict == CommandVerdict.BLOCK

    def test_bash_c_or_rm(self, guard: SafetyGuard) -> None:
        result = guard.check('bash -c "echo safe || rm -rf /usr"')
        assert result.verdict == CommandVerdict.BLOCK


# ── 17차 검증: BUG#4 — _arg_flag_chars 충돌 해결 ──


class TestArgFlagCollisionFix:
    """command -p, time -p, doas -n, exec -l 등 bool 플래그 충돌을 수정."""

    def test_command_p_rm(self, guard: SafetyGuard) -> None:
        """command -p rm — -p는 boolean (기본 PATH 사용)."""
        result = guard.check("command -p rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_time_p_rm(self, guard: SafetyGuard) -> None:
        """time -p rm — -p는 boolean (POSIX 출력)."""
        result = guard.check("time -p rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_doas_n_rm(self, guard: SafetyGuard) -> None:
        """doas -n rm — -n은 boolean (비대화형)."""
        result = guard.check("doas -n rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_exec_l_rm(self, guard: SafetyGuard) -> None:
        """exec -l rm — -l은 boolean (로그인 대시)."""
        result = guard.check("exec -l rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_exec_a_rm(self, guard: SafetyGuard) -> None:
        """exec -a fakename rm — -a NAME 인자를 건너뛰어야 한다."""
        result = guard.check("exec -a fakename rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_doas_a_rm(self, guard: SafetyGuard) -> None:
        """doas -a kerberos rm — -a STYLE 인자를 건너뛰어야 한다."""
        result = guard.check("doas -a kerberos rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_p_still_works(self, guard: SafetyGuard) -> None:
        """sudo -p 'Password:' rm — -p PROMPT 건너뛰기 여전히 동작."""
        result = guard.check("sudo -p prompt rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_nice_n_still_works(self, guard: SafetyGuard) -> None:
        """nice -n 19 rm — -n NICENESS 건너뛰기 여전히 동작."""
        result = guard.check("nice -n 19 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_strace_o_still_works(self, guard: SafetyGuard) -> None:
        """strace -o file rm — -o FILE 건너뛰기 여전히 동작."""
        result = guard.check("strace -o /tmp/log rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK


# ── 17차 검증: BUG#5 — --login 및 누락된 long 플래그 수정 ──


class TestLongFlagFixes:
    """--login 제거 및 누락된 long 플래그 추가."""

    def test_su_login_rm(self, guard: SafetyGuard) -> None:
        """su --login root rm — --login은 boolean이므로 root는 username."""
        result = guard.check('su --login root -c "rm -rf /"')
        assert result.verdict == CommandVerdict.BLOCK

    def test_nsenter_target_rm(self, guard: SafetyGuard) -> None:
        """nsenter --target 1 --mount rm — --target PID 인자 건너뛰기."""
        result = guard.check("nsenter --target 1 --mount rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_ionice_class_rm(self, guard: SafetyGuard) -> None:
        """ionice --class idle rm — --class CLASS 인자 건너뛰기."""
        result = guard.check("ionice --class idle rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_stdbuf_output_rm(self, guard: SafetyGuard) -> None:
        """stdbuf --output L rm — --output MODE 인자 건너뛰기."""
        result = guard.check("stdbuf --output L rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chroot_userspec_rm(self, guard: SafetyGuard) -> None:
        """chroot --userspec root:root / rm — --userspec 인자 건너뛰기."""
        result = guard.check("chroot --userspec root:root / rm -rf /usr")
        assert result.verdict == CommandVerdict.BLOCK


# ── 18차 검증: BUG#1 — 유니코드 이스케이프 우회 방지 ──


class TestUnicodeEscapeBypass:
    r"""$'\uXXXX' 이스케이프로 명령어를 난독화해도 차단해야 한다."""

    def test_unicode_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("$'\\u0072\\u006d' -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_unicode_mkfs(self, guard: SafetyGuard) -> None:
        result = guard.check("$'\\u006d\\u006b\\u0066\\u0073' /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_unicode_path(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -rf $'\\u002f\\u0065\\u0074\\u0063'")
        assert result.verdict == CommandVerdict.BLOCK

    def test_unicode8_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("$'\\U00000072\\U0000006d' -rf /")
        assert result.verdict == CommandVerdict.BLOCK


# ── 18차 검증: BUG#2 — script/ltrace/valgrind 우회 방지 ──


class TestScriptLtraceValgrindBypass:
    """script, ltrace, valgrind을 통한 위험 명령을 차단해야 한다."""

    def test_script_c_rm(self, guard: SafetyGuard) -> None:
        result = guard.check('script -c "rm -rf /" /dev/null')
        assert result.verdict == CommandVerdict.BLOCK

    def test_script_c_mkfs(self, guard: SafetyGuard) -> None:
        result = guard.check('script -c "mkfs.ext4 /dev/sda" /dev/null')
        assert result.verdict == CommandVerdict.BLOCK

    def test_ltrace_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("ltrace rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_ltrace_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("ltrace dd if=/dev/zero of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_valgrind_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("valgrind rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_valgrind_mkfs(self, guard: SafetyGuard) -> None:
        result = guard.check("valgrind mkfs.ext4 /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_script_rm(self, guard: SafetyGuard) -> None:
        result = guard.check('sudo script -c "rm -rf /" /dev/null')
        assert result.verdict == CommandVerdict.BLOCK

    def test_script_safe_allowed(self, guard: SafetyGuard) -> None:
        """script -c 'whoami'은 안전하므로 허용."""
        result = guard.check("script -c whoami /dev/null")
        assert result.verdict == CommandVerdict.ALLOW


# ── 18차 검증: BUG#3 — xargs -I 우회 방지 ──


class TestXargsReplaceFlagBypass:
    """xargs -I X rm 형태에서 X를 건너뛰어야 한다."""

    def test_xargs_I_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("xargs -I X rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_xargs_I_braces_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("xargs -I {} rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_xargs_I_mkfs(self, guard: SafetyGuard) -> None:
        result = guard.check("xargs -I X mkfs.ext4 /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_xargs_I_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("xargs -I X dd if=/dev/zero of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_xargs_I_shred(self, guard: SafetyGuard) -> None:
        result = guard.check("xargs -I X shred /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_xargs_merged_still_works(self, guard: SafetyGuard) -> None:
        """xargs -IX rm (머지 형태) 여전히 동작."""
        result = guard.check("xargs -IX rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK


# ── 19차 검증: skip_one_positional 누출 수정 ──


class TestSkipOnePosLeakFix:
    """skip_one_positional이 prefix 경계를 넘어 누출되지 않아야 한다."""

    def test_timeout_env_rm(self, guard: SafetyGuard) -> None:
        """timeout <val> env rm — val이 prefix로 소비되지 않아야 한다."""
        result = guard.check("timeout env rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chrt_env_rm(self, guard: SafetyGuard) -> None:
        """chrt <prio> env rm — env가 positional로 소비되면 rm이 누출."""
        result = guard.check("chrt env rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_taskset_env_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("taskset env rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chroot_env_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("chroot env rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_timeout_normal_still_works(self, guard: SafetyGuard) -> None:
        """timeout 60 rm -rf / — 정상 positional 소비 후 rm 감지."""
        result = guard.check("timeout 60 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chrt_f_99_rm(self, guard: SafetyGuard) -> None:
        """chrt -f 99 rm -rf / — 플래그 후 positional 소비 후 rm 감지."""
        result = guard.check("chrt -f 99 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_timeout_chrt_nested(self, guard: SafetyGuard) -> None:
        """timeout 60 chrt 99 rm -rf / — 다중 skip_one_pos 중첩."""
        result = guard.check("timeout 60 chrt 99 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK


# ── 19차 검증: su_skip_username 누출 수정 ──


class TestSuSkipLeakFix:
    """su_skip_username이 prefix 경계를 넘어 누출되지 않아야 한다."""

    def test_su_env_rm(self, guard: SafetyGuard) -> None:
        """su <user> env rm — env가 username으로 소비되면 rm이 누출."""
        result = guard.check("su env rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_runuser_env_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("runuser env rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sg_env_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("sg env rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_su_root_rm_still_works(self, guard: SafetyGuard) -> None:
        """su root rm -rf / — 정상 username 소비 후 rm 감지."""
        result = guard.check("su root rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_su_dash_c_rm(self, guard: SafetyGuard) -> None:
        """su -c 'rm -rf /' — -c 플래그가 su_skip을 리셋."""
        result = guard.check("su -c 'rm -rf /'")
        assert result.verdict == CommandVerdict.BLOCK


# ── 19차 검증: 인코딩된 구분자 재분할 ──


class TestEncodedSeparatorResplit:
    """인코딩된 쉘 구분자(\\x3b=;, \\x7c=|)가 디코딩 후 재분할되어야 한다."""

    def test_hex_semicolon_rm(self, guard: SafetyGuard) -> None:
        r"""echo $'\x3brm -rf /' — \x3b=; 디코딩 후 rm 감지."""
        result = guard.check("echo $'\\x3brm -rf /'")
        assert result.verdict == CommandVerdict.BLOCK

    def test_hex_pipe_rm(self, guard: SafetyGuard) -> None:
        r"""echo $'\x7crm -rf /' — \x7c=| 디코딩 후 rm 감지."""
        result = guard.check("echo $'\\x7crm -rf /'")
        assert result.verdict == CommandVerdict.BLOCK

    def test_hex_newline_rm(self, guard: SafetyGuard) -> None:
        r"""echo $'\x0arm -rf /' — \x0a=\n 디코딩 후 rm 감지."""
        result = guard.check("echo $'\\x0arm -rf /'")
        assert result.verdict == CommandVerdict.BLOCK

    def test_octal_semicolon_rm(self, guard: SafetyGuard) -> None:
        r"""echo $'\073rm -rf /' — \073=; 디코딩 후 rm 감지."""
        result = guard.check("echo $'\\073rm -rf /'")
        assert result.verdict == CommandVerdict.BLOCK

    def test_fork_bomb_not_broken(self, guard: SafetyGuard) -> None:
        """fork bomb 전체 명령어 검사가 재분할 pre-check에 의해 깨지지 않아야 한다."""
        result = guard.check(":(){ :|:& };:")
        assert result.verdict == CommandVerdict.BLOCK

    def test_normal_command_not_resplit(self, guard: SafetyGuard) -> None:
        """인코딩 없는 정상 명령은 재분할하지 않아야 한다."""
        result = guard.check("echo hello; whoami")
        assert result.verdict == CommandVerdict.ALLOW


# ── 19차 검증: 누락된 플래그 추가 ──


class TestMissingFlagsFix:
    """추가된 _cmd_specific_arg_chars 플래그 테스트."""

    def test_watch_n_rm(self, guard: SafetyGuard) -> None:
        """watch -n 5 rm -rf / — -n 5를 건너뛰고 rm 감지."""
        result = guard.check("watch -n 5 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_strace_e_rm(self, guard: SafetyGuard) -> None:
        """strace -e trace=open rm -rf / — -e를 건너뛰고 rm 감지."""
        result = guard.check("strace -e trace=open rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_strace_P_rm(self, guard: SafetyGuard) -> None:
        """strace -P /tmp rm -rf / — -P를 건너뛰고 rm 감지."""
        result = guard.check("strace -P /tmp rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_schedtool_n_rm(self, guard: SafetyGuard) -> None:
        """schedtool -n 5 rm -rf / — -n을 건너뛰고 rm 감지."""
        result = guard.check("schedtool -n 5 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_unshare_S_rm(self, guard: SafetyGuard) -> None:
        """unshare -S 1000 rm -rf / — -S를 건너뛰고 rm 감지."""
        result = guard.check("unshare -S 1000 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_unshare_G_rm(self, guard: SafetyGuard) -> None:
        """unshare -G 1000 rm -rf / — -G를 건너뛰고 rm 감지."""
        result = guard.check("unshare -G 1000 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_ltrace_L_rm(self, guard: SafetyGuard) -> None:
        """ltrace -L /lib/x86_64 rm -rf / — -L을 건너뛰고 rm 감지."""
        result = guard.check("ltrace -L /lib/x86_64 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK


# ── 20차 검증: 함수 정의 우회 방지 ──


class TestFunctionDefinitionBypass:
    """함수 정의 내 위험 명령이 감지되어야 한다."""

    def test_func_parens_brace_rm(self, guard: SafetyGuard) -> None:
        """f(){ rm -rf /; }; f — 함수 본문의 rm 감지."""
        result = guard.check("f(){ rm -rf /; }; f")
        assert result.verdict == CommandVerdict.BLOCK

    def test_func_parens_space_brace_rm(self, guard: SafetyGuard) -> None:
        """f() { rm -rf /; }; f — f() 뒤에 공백이 있는 경우."""
        result = guard.check("f() { rm -rf /; }; f")
        assert result.verdict == CommandVerdict.BLOCK

    def test_func_dd(self, guard: SafetyGuard) -> None:
        """f(){ dd if=/dev/zero of=/dev/sda; }; f"""
        result = guard.check("f(){ dd if=/dev/zero of=/dev/sda; }; f")
        assert result.verdict == CommandVerdict.BLOCK

    def test_func_mkfs(self, guard: SafetyGuard) -> None:
        """f(){ mkfs.ext4 /dev/sda; }; f"""
        result = guard.check("f(){ mkfs.ext4 /dev/sda; }; f")
        assert result.verdict == CommandVerdict.BLOCK

    def test_func_chmod(self, guard: SafetyGuard) -> None:
        """f(){ chmod -R 777 /; }; f"""
        result = guard.check("f(){ chmod -R 777 /; }; f")
        assert result.verdict == CommandVerdict.BLOCK

    def test_function_keyword_rm(self, guard: SafetyGuard) -> None:
        """function g { rm -rf /; }; g — function 키워드 사용."""
        result = guard.check("function g { rm -rf /; }; g")
        assert result.verdict == CommandVerdict.BLOCK

    def test_function_keyword_dd(self, guard: SafetyGuard) -> None:
        """function g { dd if=/dev/zero of=/dev/sda; }; g"""
        result = guard.check("function g { dd if=/dev/zero of=/dev/sda; }; g")
        assert result.verdict == CommandVerdict.BLOCK

    def test_func_shred(self, guard: SafetyGuard) -> None:
        """f(){ shred /dev/sda; }; f"""
        result = guard.check("f(){ shred /dev/sda; }; f")
        assert result.verdict == CommandVerdict.BLOCK


# ── 20차 검증: trap 우회 방지 ──


class TestTrapBypass:
    """trap 명령어 내 위험 명령이 감지되어야 한다."""

    def test_trap_rm_exit(self, guard: SafetyGuard) -> None:
        """trap 'rm -rf /' EXIT — EXIT 핸들러의 rm 감지."""
        result = guard.check("trap 'rm -rf /' EXIT")
        assert result.verdict == CommandVerdict.BLOCK

    def test_trap_dd_sigint(self, guard: SafetyGuard) -> None:
        """trap 'dd if=/dev/zero of=/dev/sda' SIGINT"""
        result = guard.check("trap 'dd if=/dev/zero of=/dev/sda' SIGINT")
        assert result.verdict == CommandVerdict.BLOCK

    def test_trap_mkfs_sigterm(self, guard: SafetyGuard) -> None:
        """trap 'mkfs.ext4 /dev/sda' SIGTERM"""
        result = guard.check("trap 'mkfs.ext4 /dev/sda' SIGTERM")
        assert result.verdict == CommandVerdict.BLOCK

    def test_trap_safe_allowed(self, guard: SafetyGuard) -> None:
        """trap 'echo bye' EXIT — 안전한 핸들러는 허용."""
        result = guard.check("trap 'echo bye' EXIT")
        assert result.verdict == CommandVerdict.ALLOW


# ── 20차 검증: 추가 디스크 도구 차단 ──


class TestAdditionalDiskTools:
    """fdisk, parted, gdisk, sgdisk, hdparm, badblocks 차단."""

    def test_fdisk(self, guard: SafetyGuard) -> None:
        result = guard.check("fdisk /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_parted(self, guard: SafetyGuard) -> None:
        result = guard.check("parted /dev/sda mklabel gpt")
        assert result.verdict == CommandVerdict.BLOCK

    def test_gdisk(self, guard: SafetyGuard) -> None:
        result = guard.check("gdisk /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sgdisk_zap(self, guard: SafetyGuard) -> None:
        result = guard.check("sgdisk -Z /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_hdparm_erase(self, guard: SafetyGuard) -> None:
        result = guard.check("hdparm --security-erase NULL /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_badblocks_write(self, guard: SafetyGuard) -> None:
        result = guard.check("badblocks -w /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_fdisk(self, guard: SafetyGuard) -> None:
        result = guard.check("sudo fdisk /dev/nvme0n1")
        assert result.verdict == CommandVerdict.BLOCK


# ── 20차 검증: teardown phantom reference 수정 ──


class TestTeardownPhantomReference:
    """teardown_environment에서 phantom reference가 발생하지 않아야 한다."""

    def test_teardown_without_setup_stop_fails(self) -> None:
        """setup 없이 teardown 후 stop 실패 시 phantom reference 없어야 한다."""
        from unittest.mock import MagicMock, patch

        mock_executor = MagicMock()
        mock_executor.stop_environment.side_effect = Exception("stop failed")

        with patch(
            "orchestrator.execution_orchestrator.DockerExecutor", return_value=mock_executor
        ):
            from orchestrator.execution_orchestrator import ExecutionOrchestrator

            orch = ExecutionOrchestrator()
            orch._docker_executor = mock_executor
            # _active_executions is 0
            with suppress(Exception):
                orch.teardown_environment()
            # phantom reference가 생기지 않아야 한다
            assert orch._active_executions == 0


# ── 21차 검증: 함수 정의 space 형태 우회 방지 ──


class TestFunctionDefinitionSpaceBypass:
    """f () 형태 (공백 포함) 함수 정의 내 위험 명령이 감지되어야 한다."""

    def test_func_space_parens_brace_rm(self, guard: SafetyGuard) -> None:
        """f (){ rm -rf /; }; f — f 뒤에 공백이 있는 경우."""
        result = guard.check("f (){ rm -rf /; }; f")
        assert result.verdict == CommandVerdict.BLOCK

    def test_func_space_parens_space_brace_rm(self, guard: SafetyGuard) -> None:
        """f () { rm -rf /; }; f — 공백이 더 많은 경우."""
        result = guard.check("f () { rm -rf /; }; f")
        assert result.verdict == CommandVerdict.BLOCK

    def test_func_space_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("f (){ dd if=/dev/zero of=/dev/sda; }; f")
        assert result.verdict == CommandVerdict.BLOCK

    def test_func_space_mkfs(self, guard: SafetyGuard) -> None:
        result = guard.check("f (){ mkfs.ext4 /dev/sda; }; f")
        assert result.verdict == CommandVerdict.BLOCK

    def test_func_space_shred(self, guard: SafetyGuard) -> None:
        result = guard.check("f (){ shred /dev/sda; }; f")
        assert result.verdict == CommandVerdict.BLOCK

    def test_myfunc_space(self, guard: SafetyGuard) -> None:
        result = guard.check("myfunc (){ rm -rf /; }; myfunc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_function_keyword_space_parens(self, guard: SafetyGuard) -> None:
        """function f () { rm -rf /; }; f"""
        result = guard.check("function f () { rm -rf /; }; f")
        assert result.verdict == CommandVerdict.BLOCK


# ── 21차 검증: case/esac 우회 방지 ──


class TestCaseEsacBypass:
    """case...in...esac 내 위험 명령이 감지되어야 한다."""

    def test_case_wildcard_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("case x in *) rm -rf /;; esac")
        assert result.verdict == CommandVerdict.BLOCK

    def test_case_literal_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("case x in x) rm -rf /;; esac")
        assert result.verdict == CommandVerdict.BLOCK

    def test_case_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("case x in *) dd if=/dev/zero of=/dev/sda;; esac")
        assert result.verdict == CommandVerdict.BLOCK

    def test_case_mkfs(self, guard: SafetyGuard) -> None:
        result = guard.check("case x in *) mkfs.ext4 /dev/sda;; esac")
        assert result.verdict == CommandVerdict.BLOCK

    def test_case_chmod(self, guard: SafetyGuard) -> None:
        result = guard.check("case x in *) chmod -R 777 /;; esac")
        assert result.verdict == CommandVerdict.BLOCK

    def test_case_shred(self, guard: SafetyGuard) -> None:
        result = guard.check("case x in *) shred /dev/sda;; esac")
        assert result.verdict == CommandVerdict.BLOCK


# ── 21차 검증: root-level glob 우회 방지 ──


class TestRootLevelGlobBypass:
    """root-level glob 패턴이 시스템 경로로 감지되어야 한다."""

    def test_rm_triple_question(self, guard: SafetyGuard) -> None:
        """rm -rf /??? — /bin, /dev, /etc 등에 매칭."""
        result = guard.check("rm -rf /???")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_double_question(self, guard: SafetyGuard) -> None:
        """rm -rf /?? — root-level glob이므로 차단."""
        result = guard.check("rm -rf /??")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_single_question(self, guard: SafetyGuard) -> None:
        """rm -rf /? — /? 는 /* 와 유사하게 root-level glob."""
        result = guard.check("rm -rf /?")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_e_question_c(self, guard: SafetyGuard) -> None:
        """rm -rf /e?c — /etc에 매칭."""
        result = guard.check("rm -rf /e?c")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_b_star_n(self, guard: SafetyGuard) -> None:
        """rm -rf /b*n — /bin에 매칭."""
        result = guard.check("rm -rf /b*n")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_u_star_r(self, guard: SafetyGuard) -> None:
        """rm -rf /u*r — /usr에 매칭."""
        result = guard.check("rm -rf /u*r")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_tmp_glob_still_allowed(self, guard: SafetyGuard) -> None:
        """rm -rf /tmp* — /tmp는 시스템 디렉토리가 아니므로 허용."""
        result = guard.check("rm -rf /tmp*")
        assert result.verdict == CommandVerdict.ALLOW

    def test_stripped_glob_root(self, guard: SafetyGuard) -> None:
        """rm -rf /??? 에서 rstrip('*?') → / 가 root로 감지."""
        result = guard.check("rm -rf /????")
        assert result.verdict == CommandVerdict.BLOCK

    def test_question_root_prefix(self, guard: SafetyGuard) -> None:
        """rm -rf /???? — root-level glob 패턴."""
        result = guard.check("rm -rf /????")
        assert result.verdict == CommandVerdict.BLOCK


# ── 22차 검증: 함수 이름 특수문자 우회 방지 ──


class TestFuncNameSpecialChars:
    """하이픈/점/콜론 등 특수문자가 포함된 함수 이름도 감지되어야 한다."""

    def test_hyphen_func_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("x-y(){ rm -rf /; }; x-y")
        assert result.verdict == CommandVerdict.BLOCK

    def test_dot_func_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("a.b(){ rm -rf /etc; }; a.b")
        assert result.verdict == CommandVerdict.BLOCK

    def test_colon_func_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("a:b(){ dd if=/dev/zero of=/dev/sda; }; a:b")
        assert result.verdict == CommandVerdict.BLOCK

    def test_my_func_mkfs(self, guard: SafetyGuard) -> None:
        result = guard.check("my-func(){ mkfs.ext4 /dev/sda; }; my-func")
        assert result.verdict == CommandVerdict.BLOCK

    def test_my_func_chmod(self, guard: SafetyGuard) -> None:
        result = guard.check("my-func(){ chmod -R 777 /; }; my-func")
        assert result.verdict == CommandVerdict.BLOCK


# ── 22차 검증: character class glob 우회 방지 ──


class TestCharClassGlobBypass:
    """[...] glob 패턴이 시스템 경로로 감지되어야 한다."""

    def test_rm_bracket_etc(self, guard: SafetyGuard) -> None:
        """rm -rf /[e]tc — /etc에 매칭."""
        result = guard.check("rm -rf /[e]tc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_bracket_usr(self, guard: SafetyGuard) -> None:
        """rm -rf /[u]sr — /usr에 매칭."""
        result = guard.check("rm -rf /[u]sr")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_bracket_bin(self, guard: SafetyGuard) -> None:
        """rm -rf /[b]in — /bin에 매칭."""
        result = guard.check("rm -rf /[b]in")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_bracket_range(self, guard: SafetyGuard) -> None:
        """rm -rf /[a-z]tc — range가 'e'에 매칭."""
        result = guard.check("rm -rf /[a-z]tc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_bracket_negation(self, guard: SafetyGuard) -> None:
        """rm -rf /[!x]in — negation이 'b'에 매칭."""
        result = guard.check("rm -rf /[!x]in")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_bracket(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R 777 /[e]tc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_shred_bracket(self, guard: SafetyGuard) -> None:
        result = guard.check("shred /[e]tc/passwd")
        assert result.verdict == CommandVerdict.BLOCK

    def test_bracket_non_system_allowed(self, guard: SafetyGuard) -> None:
        """rm -rf /[t]mp — /tmp는 시스템 디렉토리가 아니므로 허용."""
        result = guard.check("rm -rf /[t]mp")
        assert result.verdict == CommandVerdict.ALLOW


# ── 22차 검증: brace expansion 명령 우회 방지 ──


class TestBraceExpansionCommandBypass:
    """중괄호 확장으로 구성된 명령이 감지되어야 한다."""

    def test_brace_rm(self, guard: SafetyGuard) -> None:
        """{rm,-rf,/} → rm -rf /"""
        result = guard.check("{rm,-rf,/}")
        assert result.verdict == CommandVerdict.BLOCK

    def test_brace_rm_etc(self, guard: SafetyGuard) -> None:
        """{rm,-rf,/etc} → rm -rf /etc"""
        result = guard.check("{rm,-rf,/etc}")
        assert result.verdict == CommandVerdict.BLOCK

    def test_brace_dd(self, guard: SafetyGuard) -> None:
        """{dd,if=/dev/zero,of=/dev/sda}"""
        result = guard.check("{dd,if=/dev/zero,of=/dev/sda}")
        assert result.verdict == CommandVerdict.BLOCK

    def test_brace_chmod(self, guard: SafetyGuard) -> None:
        """{chmod,-R,777,/}"""
        result = guard.check("{chmod,-R,777,/}")
        assert result.verdict == CommandVerdict.BLOCK

    def test_brace_mkfs(self, guard: SafetyGuard) -> None:
        """{mkfs.ext4,/dev/sda}"""
        result = guard.check("{mkfs.ext4,/dev/sda}")
        assert result.verdict == CommandVerdict.BLOCK

    def test_brace_shred(self, guard: SafetyGuard) -> None:
        """{shred,/dev/sda}"""
        result = guard.check("{shred,/dev/sda}")
        assert result.verdict == CommandVerdict.BLOCK


# ── 23차 검증: 서브쉘 명령 위치 우회 방지 ──


class TestSubshellCommandPositionBypass:
    """$(echo CMD) 형태로 명령 위치를 구성하는 우회가 차단되어야 한다."""

    def test_echo_rm(self, guard: SafetyGuard) -> None:
        """$(echo rm) -rf / → rm -rf /"""
        result = guard.check("$(echo rm) -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_echo_rm_etc(self, guard: SafetyGuard) -> None:
        result = guard.check("$(echo rm) -rf /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_echo_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("$(echo dd) if=/dev/zero of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_echo_mkfs(self, guard: SafetyGuard) -> None:
        result = guard.check("$(echo mkfs.ext4) /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_echo_shred(self, guard: SafetyGuard) -> None:
        result = guard.check("$(echo shred) /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_echo_chmod(self, guard: SafetyGuard) -> None:
        result = guard.check("$(echo chmod) -R 777 /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_printf_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("$(printf rm) -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_echo_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("sudo $(echo rm) -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_backtick_echo_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("`echo rm` -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_backtick_echo_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("`echo dd` if=/dev/zero of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_echo_safe_allowed(self, guard: SafetyGuard) -> None:
        """$(echo ls) /tmp — 안전한 명령은 허용."""
        result = guard.check("$(echo ls) /tmp")
        assert result.verdict == CommandVerdict.ALLOW

    def test_redirect_via_subshell(self, guard: SafetyGuard) -> None:
        """echo x > $(echo /dev/sda) — 서브쉘로 리다이렉션 대상 구성."""
        result = guard.check("echo x > $(echo /dev/sda)")
        assert result.verdict == CommandVerdict.BLOCK

    def test_echo_n_flag_rm(self, guard: SafetyGuard) -> None:
        """$(echo -n rm) -rf / — echo 플래그 건너뛰기."""
        result = guard.check("$(echo -n rm) -rf /")
        assert result.verdict == CommandVerdict.BLOCK


# ── 24차 검증: 이중 인코딩된 서브쉘 우회 방지 ──


class TestDoubleEncodedSubshellBypass:
    r"""hex 인코딩된 $, (, ) 로 서브쉘을 구성하는 우회가 차단되어야 한다."""

    def test_hex_encoded_echo_rm(self, guard: SafetyGuard) -> None:
        r"""$'\x24\x28echo rm\x29' -rf / → $(echo rm) -rf / → rm -rf /"""
        result = guard.check("$'\\x24\\x28echo rm\\x29' -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_hex_encoded_backtick_rm(self, guard: SafetyGuard) -> None:
        r"""$'\x60echo rm\x60' -rf / → `echo rm` -rf / → rm -rf /"""
        result = guard.check("$'\\x60echo rm\\x60' -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_hex_encoded_echo_dd(self, guard: SafetyGuard) -> None:
        r"""$'\x24\x28echo dd\x29' if=/dev/zero of=/dev/sda"""
        result = guard.check("$'\\x24\\x28echo dd\\x29' if=/dev/zero of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_hex_encoded_echo_mkfs(self, guard: SafetyGuard) -> None:
        r"""$'\x24\x28echo mkfs\x29' /dev/sda"""
        result = guard.check("$'\\x24\\x28echo mkfs\\x29' /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_hex_encoded_echo_shred(self, guard: SafetyGuard) -> None:
        r"""$'\x24\x28echo shred\x29' /dev/sda"""
        result = guard.check("$'\\x24\\x28echo shred\\x29' /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_hex_encoded_echo_chmod(self, guard: SafetyGuard) -> None:
        r"""$'\x24\x28echo chmod\x29' -R 777 /"""
        result = guard.check("$'\\x24\\x28echo chmod\\x29' -R 777 /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_octal_encoded_echo_rm(self, guard: SafetyGuard) -> None:
        r"""$'\044\050echo rm\051' -rf / → $(echo rm) -rf /"""
        result = guard.check("$'\\044\\050echo rm\\051' -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_unicode_encoded_echo_rm(self, guard: SafetyGuard) -> None:
        r"""$'\u0024\u0028echo rm\u0029' -rf / → $(echo rm) -rf /"""
        result = guard.check("$'\\u0024\\u0028echo rm\\u0029' -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_mixed_encoding_echo_rm(self, guard: SafetyGuard) -> None:
        r"""$'\x24(echo rm)' -rf / — 부분 인코딩."""
        result = guard.check("$'\\x24(echo rm)' -rf /")
        assert result.verdict == CommandVerdict.BLOCK


# ── 25차 검증: printf 포맷 문자열, 공백, xargs 플래그 우회 방지 ──


class TestPrintfFormatBypass:
    """printf 포맷 문자열을 사용한 서브쉘 우회가 차단되어야 한다."""

    def test_printf_format_rm(self, guard: SafetyGuard) -> None:
        """$(printf '%s' rm) -rf /"""
        result = guard.check("$(printf '%s' rm) -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_printf_format_dd(self, guard: SafetyGuard) -> None:
        result = guard.check("$(printf '%s' dd) if=/dev/zero of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_printf_format_mkfs(self, guard: SafetyGuard) -> None:
        result = guard.check("$(printf '%s' mkfs.ext4) /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_backtick_printf_format_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("`printf '%s' rm` -rf /")
        assert result.verdict == CommandVerdict.BLOCK


class TestSubshellSpaceBypass:
    """서브쉘 내부 공백이 있어도 감지되어야 한다."""

    def test_trailing_space_echo_rm(self, guard: SafetyGuard) -> None:
        """$(echo rm ) -rf / — 닫는 괄호 전 공백."""
        result = guard.check("$(echo rm ) -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_leading_space_echo_rm(self, guard: SafetyGuard) -> None:
        """$( echo rm) -rf / — 여는 괄호 후 공백."""
        result = guard.check("$( echo rm) -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_both_spaces_echo_rm(self, guard: SafetyGuard) -> None:
        """$( echo rm ) -rf / — 양쪽 공백."""
        result = guard.check("$( echo rm ) -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_backtick_spaces(self, guard: SafetyGuard) -> None:
        """` echo rm ` -rf / — 백틱 내부 공백."""
        result = guard.check("` echo rm ` -rf /")
        assert result.verdict == CommandVerdict.BLOCK


class TestXargsNPFlags:
    """xargs -n/-P/-d 플래그의 인자가 올바르게 건너뛰어야 한다."""

    def test_xargs_n_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("xargs -n 1 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_xargs_P_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("xargs -P 4 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_xargs_d_rm(self, guard: SafetyGuard) -> None:
        result = guard.check("xargs -d '\\n' rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_xargs_n_P_combined(self, guard: SafetyGuard) -> None:
        result = guard.check("xargs -n 1 -P 4 rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK


# ── 26차 비판적 검증 회귀 테스트 ──


class TestNullByteBypass:
    """Null 바이트 삽입으로 안전 검사를 우회하는 시도를 차단해야 한다."""

    def test_null_in_rm(self, guard: SafetyGuard) -> None:
        """rm\x00 -rf / — null 바이트로 명령어 이름 분리."""
        result = guard.check("rm\x00 -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_null_in_path(self, guard: SafetyGuard) -> None:
        """rm -rf /\x00etc — null 바이트로 경로 분리."""
        result = guard.check("rm -rf /\x00etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_null_between_flag_and_path(self, guard: SafetyGuard) -> None:
        """rm -rf\x00 / — null 바이트로 플래그와 경로 분리."""
        result = guard.check("rm -rf\x00 /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_multiple_nulls(self, guard: SafetyGuard) -> None:
        """여러 null 바이트가 삽입된 경우."""
        result = guard.check("r\x00m\x00 -rf /\x00")
        assert result.verdict == CommandVerdict.BLOCK

    def test_null_safe_command_allowed(self, guard: SafetyGuard) -> None:
        """안전한 명령에 null이 있어도 허용."""
        result = guard.check("echo\x00 hello")
        assert result.verdict == CommandVerdict.ALLOW


class TestTildeExpansionBypass:
    """틸드 확장을 통한 시스템 경로 우회를 차단해야 한다."""

    def test_tilde_root_rm(self, guard: SafetyGuard) -> None:
        """rm -rf ~root — ~root은 /root로 확장."""
        result = guard.check("rm -rf ~root")
        assert result.verdict == CommandVerdict.BLOCK

    def test_tilde_root_slash(self, guard: SafetyGuard) -> None:
        """rm -rf ~root/ — ~root/은 /root/로 확장."""
        result = guard.check("rm -rf ~root/")
        assert result.verdict == CommandVerdict.BLOCK

    def test_tilde_home_user(self, guard: SafetyGuard) -> None:
        """rm -rf ~/ — ~/은 /home/user/로 확장."""
        result = guard.check("rm -rf ~/")
        assert result.verdict == CommandVerdict.BLOCK

    def test_tilde_named_user(self, guard: SafetyGuard) -> None:
        """chmod -R 777 ~admin — ~admin은 /home/admin/으로 확장."""
        result = guard.check("chmod -R 777 ~admin")
        assert result.verdict == CommandVerdict.BLOCK

    def test_tilde_in_safe_command(self, guard: SafetyGuard) -> None:
        """안전한 명령에서의 틸드는 허용."""
        result = guard.check("ls ~/documents")
        assert result.verdict == CommandVerdict.ALLOW

    def test_tilde_root_shred(self, guard: SafetyGuard) -> None:
        """shred ~root/.bashrc — ~root 경로 대상 shred."""
        result = guard.check("shred ~root/.bashrc")
        assert result.verdict == CommandVerdict.BLOCK


class TestNestedBraceExpansionBypass:
    """중첩 중괄호 확장을 통한 우회를 차단해야 한다."""

    def test_nested_brace_rm(self, guard: SafetyGuard) -> None:
        """{rm,-rf,/{etc,usr}} — 중첩 중괄호로 rm -rf /etc /usr 구성."""
        result = guard.check("{rm,-rf,/{etc,usr}}")
        assert result.verdict == CommandVerdict.BLOCK

    def test_nested_brace_path_only(self, guard: SafetyGuard) -> None:
        """rm -rf /{etc,usr,var} — 경로의 중괄호 확장."""
        result = guard.check("rm -rf /{etc,usr,var}")
        assert result.verdict == CommandVerdict.BLOCK

    def test_deeply_nested_braces(self, guard: SafetyGuard) -> None:
        """{rm,-rf,/{etc,{bin,sbin}}} — 이중 중첩."""
        result = guard.check("{rm,-rf,/{etc,{bin,sbin}}}")
        assert result.verdict == CommandVerdict.BLOCK

    def test_nested_brace_safe_allowed(self, guard: SafetyGuard) -> None:
        """echo {a,b,c} — 안전한 중괄호 확장은 허용."""
        result = guard.check("echo {a,b,c}")
        assert result.verdict == CommandVerdict.ALLOW

    def test_simple_brace_still_works(self, guard: SafetyGuard) -> None:
        """{rm,-rf,/} — 기존 단순 중괄호 확장이 여전히 작동."""
        result = guard.check("{rm,-rf,/}")
        assert result.verdict == CommandVerdict.BLOCK

    def test_brace_with_prefix(self, guard: SafetyGuard) -> None:
        """sudo {rm,-rf,/{etc,usr}} — prefix + 중첩 중괄호."""
        result = guard.check("sudo {rm,-rf,/{etc,usr}}")
        assert result.verdict == CommandVerdict.BLOCK


# ── 28차 비판적 검증 회귀 테스트 ──


class TestGlobCommandNameBypass:
    """명령어 이름에 glob 패턴을 사용한 우회를 차단해야 한다."""

    def test_glob_rm(self, guard: SafetyGuard) -> None:
        """/?in/r? -rf / — glob으로 /bin/rm 매칭."""
        result = guard.check("/?in/r? -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_glob_rm_star(self, guard: SafetyGuard) -> None:
        """/bin/r* -rf / — asterisk glob."""
        result = guard.check("/bin/r* -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_glob_mkfs(self, guard: SafetyGuard) -> None:
        """/sbin/mk?s.ext4 /dev/sda — glob mkfs."""
        result = guard.check("/sbin/mk?s.ext4 /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_glob_shred(self, guard: SafetyGuard) -> None:
        """shre? /dev/sda — glob shred."""
        result = guard.check("shre? /dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_glob_dd(self, guard: SafetyGuard) -> None:
        """d? if=/dev/zero of=/dev/sda — glob dd."""
        result = guard.check("d? if=/dev/zero of=/dev/sda")
        assert result.verdict == CommandVerdict.BLOCK

    def test_glob_chmod(self, guard: SafetyGuard) -> None:
        """chmo? -R 777 / — glob chmod."""
        result = guard.check("chmo? -R 777 /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_glob_safe_command(self, guard: SafetyGuard) -> None:
        """ech? hello — 안전한 명령의 glob은 허용."""
        result = guard.check("ech? hello")
        assert result.verdict == CommandVerdict.ALLOW


class TestDotPathBypass:
    """rm -rf . 또는 .. 로 현재/상위 디렉토리 삭제를 차단해야 한다."""

    def test_rm_rf_dot(self, guard: SafetyGuard) -> None:
        """rm -rf . — 현재 디렉토리 삭제."""
        result = guard.check("rm -rf .")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_rf_dotdot(self, guard: SafetyGuard) -> None:
        """rm -rf .. — 상위 디렉토리 삭제."""
        result = guard.check("rm -rf ..")
        assert result.verdict == CommandVerdict.BLOCK

    def test_cd_root_rm_dot(self, guard: SafetyGuard) -> None:
        """cd / && rm -rf . — cd 후 현재 디렉토리(root) 삭제."""
        result = guard.check("cd / && rm -rf .")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_rm_rf_dot(self, guard: SafetyGuard) -> None:
        """sudo rm -rf . — sudo로 현재 디렉토리 삭제."""
        result = guard.check("sudo rm -rf .")
        assert result.verdict == CommandVerdict.BLOCK

    def test_ls_dot_safe(self, guard: SafetyGuard) -> None:
        """ls . — 안전한 명령에서의 . 은 허용."""
        result = guard.check("ls .")
        assert result.verdict == CommandVerdict.ALLOW

    def test_cat_dot_safe(self, guard: SafetyGuard) -> None:
        """cat . — 안전한 명령에서의 . 은 허용."""
        result = guard.check("cat .")
        assert result.verdict == CommandVerdict.ALLOW

    def test_chown_R_dot(self, guard: SafetyGuard) -> None:
        """chown -R nobody:nogroup . — 재귀적 소유권 변경 차단."""
        result = guard.check("chown -R nobody:nogroup .")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chown_R_dotdot(self, guard: SafetyGuard) -> None:
        """chown -R nobody:nogroup .. — 재귀적 소유권 변경 차단."""
        result = guard.check("chown -R nobody:nogroup ..")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_R_dot(self, guard: SafetyGuard) -> None:
        """chmod -R 777 . — 재귀적 권한 변경 차단."""
        result = guard.check("chmod -R 777 .")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_R_dotdot(self, guard: SafetyGuard) -> None:
        """chmod -R 777 .. — 재귀적 권한 변경 차단."""
        result = guard.check("chmod -R 777 ..")
        assert result.verdict == CommandVerdict.BLOCK

    def test_find_dot_delete_safe(self, guard: SafetyGuard) -> None:
        """find . -name '*.tmp' -delete — find에서의 .은 허용 (False positive 방지)."""
        result = guard.check("find . -name '*.tmp' -delete")
        assert result.verdict == CommandVerdict.ALLOW


class TestBraceExpansionContextBypass:
    """30차 검증: 중괄호 확장 시 주변 토큰 컨텍스트 포함 검증.

    bash에서 {rm,-rf} / 는 rm -rf / 로 확장된다.
    기존 코드는 중괄호 토큰만 확장하고 주변 경로를 누락했다.
    """

    def test_brace_cmd_flags_separate_path_root(self, guard: SafetyGuard) -> None:
        """{rm,-rf} / — 중괄호 + 별도 경로."""
        result = guard.check("{rm,-rf} /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_brace_cmd_flags_separate_path_etc(self, guard: SafetyGuard) -> None:
        """{rm,-rf} /etc — 중괄호 + 별도 시스템 경로."""
        result = guard.check("{rm,-rf} /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_brace_in_flags_root(self, guard: SafetyGuard) -> None:
        """rm -{r,f} / — 플래그에 중괄호."""
        result = guard.check("rm -{r,f} /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_brace_in_flags_etc(self, guard: SafetyGuard) -> None:
        """rm -{r,f} /etc — 플래그에 중괄호 + 시스템 경로."""
        result = guard.check("rm -{r,f} /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_brace_separate_path(self, guard: SafetyGuard) -> None:
        """{chmod,-R,777} / — chmod 중괄호 + 별도 경로."""
        result = guard.check("{chmod,-R,777} /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_brace_cmd(self, guard: SafetyGuard) -> None:
        """sudo {rm,-rf} /etc — sudo + 중괄호 명령."""
        result = guard.check("sudo {rm,-rf} /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_brace_all_in_one_still_works(self, guard: SafetyGuard) -> None:
        """{rm,-rf,/} — 전부 한 토큰 (기존 동작 유지)."""
        result = guard.check("{rm,-rf,/}")
        assert result.verdict == CommandVerdict.BLOCK

    def test_brace_safe_command(self, guard: SafetyGuard) -> None:
        """echo {1,2,3} — 안전한 명령의 중괄호는 허용."""
        result = guard.check("echo {1,2,3}")
        assert result.verdict == CommandVerdict.ALLOW

    def test_brace_safe_ls(self, guard: SafetyGuard) -> None:
        """ls {/tmp,/var/tmp} — 안전한 명령은 허용."""
        result = guard.check("ls {/tmp,/var/tmp}")
        assert result.verdict == CommandVerdict.ALLOW


class TestXargsRmBypass:
    """30차 검증: xargs rm -rf 파이프라인 우회.

    xargs rm -rf 는 경로를 stdin에서 받으므로 경로 검증이 불가능하다.
    재귀 삭제 플래그가 있고 명시적 경로가 없으면 차단한다.
    """

    def test_find_root_xargs_rm(self, guard: SafetyGuard) -> None:
        """find / | xargs rm -rf — 루트 전체 삭제."""
        result = guard.check("find / -name '*.log' | xargs rm -rf")
        assert result.verdict == CommandVerdict.BLOCK

    def test_echo_pipe_xargs_rm(self, guard: SafetyGuard) -> None:
        """echo /etc | xargs rm -rf — stdin 경로 삭제."""
        result = guard.check("echo /etc | xargs rm -rf")
        assert result.verdict == CommandVerdict.BLOCK

    def test_xargs_rm_no_recursive_safe(self, guard: SafetyGuard) -> None:
        """xargs rm — 재귀 없는 단일 파일 삭제는 허용."""
        result = guard.check("echo /tmp/test.txt | xargs rm")
        assert result.verdict == CommandVerdict.ALLOW

    def test_xargs_rm_explicit_path_safe(self, guard: SafetyGuard) -> None:
        """xargs rm -rf /tmp/dir — 명시적 안전 경로는 허용."""
        result = guard.check("xargs rm -rf /tmp/dir")
        assert result.verdict == CommandVerdict.ALLOW

    def test_xargs_rm_explicit_system_path(self, guard: SafetyGuard) -> None:
        """xargs rm -rf /etc — 명시적 시스템 경로는 기존 로직으로 차단."""
        result = guard.check("xargs rm -rf /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_xargs_placeholder_rm(self, guard: SafetyGuard) -> None:
        """xargs -I{} rm -rf {} — 플레이스홀더는 경로가 아님 → 차단."""
        result = guard.check("find / | xargs -I{} rm -rf {}")
        assert result.verdict == CommandVerdict.BLOCK

    def test_xargs_null_rm(self, guard: SafetyGuard) -> None:
        """xargs -0 rm -rf — null 구분자도 stdin 경로."""
        result = guard.check("find / -print0 | xargs -0 rm -rf")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_xargs_rm(self, guard: SafetyGuard) -> None:
        """sudo xargs rm -rf — sudo 경유 xargs."""
        result = guard.check("sudo xargs rm -rf")
        assert result.verdict == CommandVerdict.BLOCK
