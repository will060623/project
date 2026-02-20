"""Safety Guard 단위 테스트."""

import sys
from pathlib import Path

# 프로젝트 루트를 path에 추가
PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT.parent))

from common.safety_guard import CommandVerdict, SafetyGuard
from shared.exceptions import SecurityError

import pytest


@pytest.fixture
def guard() -> SafetyGuard:
    return SafetyGuard()


# ── 차단 명령어 테스트 ──


class TestBlockedCommands:
    def test_rm_rf_root(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_rf_root_with_spaces(self, guard: SafetyGuard) -> None:
        result = guard.check("rm  -rf  /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_rf_etc(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -rf /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_rf_home(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -rf /home/victim")
        assert result.verdict == CommandVerdict.BLOCK

    def test_sudo_rm_rf(self, guard: SafetyGuard) -> None:
        result = guard.check("sudo rm -rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_uppercase_R(self, guard: SafetyGuard) -> None:
        """rm -Rf / (대문자 R) 차단 회귀 방지."""
        result = guard.check("rm -Rf /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_uppercase_rF(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -rF /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_rm_uppercase_RF_etc(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -RF /etc")
        assert result.verdict == CommandVerdict.BLOCK

    def test_mkfs(self, guard: SafetyGuard) -> None:
        result = guard.check("mkfs.ext4 /dev/sda1")
        assert result.verdict == CommandVerdict.BLOCK

    def test_dd_zero(self, guard: SafetyGuard) -> None:
        result = guard.check("dd if=/dev/zero of=/dev/sda bs=1M")
        assert result.verdict == CommandVerdict.BLOCK

    def test_fork_bomb(self, guard: SafetyGuard) -> None:
        result = guard.check(":(){ :|:& };:")
        assert result.verdict == CommandVerdict.BLOCK

    def test_chmod_777_root(self, guard: SafetyGuard) -> None:
        result = guard.check("chmod -R 777 /")
        assert result.verdict == CommandVerdict.BLOCK

    def test_validate_or_raise_blocks(self, guard: SafetyGuard) -> None:
        with pytest.raises(SecurityError):
            guard.validate_or_raise("rm -rf /")


# ── VM 전용 명령어 테스트 ──


class TestVmOnlyCommands:
    def test_insmod_in_docker(self, guard: SafetyGuard) -> None:
        result = guard.check("insmod rootkit.ko", execution_mode="docker")
        assert result.verdict == CommandVerdict.WARN_VM_ONLY

    def test_insmod_in_vm(self, guard: SafetyGuard) -> None:
        result = guard.check("insmod rootkit.ko", execution_mode="vm")
        assert result.verdict == CommandVerdict.ALLOW

    def test_modprobe_in_docker(self, guard: SafetyGuard) -> None:
        result = guard.check("modprobe usb_storage", execution_mode="docker")
        assert result.verdict == CommandVerdict.WARN_VM_ONLY

    def test_kexec_in_docker(self, guard: SafetyGuard) -> None:
        result = guard.check("kexec -l /boot/vmlinuz", execution_mode="docker")
        assert result.verdict == CommandVerdict.WARN_VM_ONLY

    def test_dev_mem_in_docker(self, guard: SafetyGuard) -> None:
        result = guard.check("cat /dev/mem", execution_mode="docker")
        assert result.verdict == CommandVerdict.WARN_VM_ONLY

    def test_dev_kmem_in_docker(self, guard: SafetyGuard) -> None:
        result = guard.check("cat /dev/kmem", execution_mode="docker")
        assert result.verdict == CommandVerdict.WARN_VM_ONLY


# ── 허용 명령어 테스트 ──


class TestAllowedCommands:
    def test_whoami(self, guard: SafetyGuard) -> None:
        result = guard.check("whoami")
        assert result.verdict == CommandVerdict.ALLOW

    def test_nmap(self, guard: SafetyGuard) -> None:
        result = guard.check("nmap -sT -p 22,80 10.10.0.3")
        assert result.verdict == CommandVerdict.ALLOW

    def test_ssh(self, guard: SafetyGuard) -> None:
        result = guard.check("sshpass -p 'password123' ssh victim@10.10.0.3 'id'")
        assert result.verdict == CommandVerdict.ALLOW

    def test_curl(self, guard: SafetyGuard) -> None:
        result = guard.check("curl -s http://10.10.0.3")
        assert result.verdict == CommandVerdict.ALLOW

    def test_rm_normal_file(self, guard: SafetyGuard) -> None:
        result = guard.check("rm /tmp/test.txt")
        assert result.verdict == CommandVerdict.ALLOW

    def test_rm_f_tmpfile(self, guard: SafetyGuard) -> None:
        """rm -f로 일반 파일 삭제는 허용해야 함 (이전 오탐 버그 회귀 방지)."""
        result = guard.check("rm -f /tmp/test")
        assert result.verdict == CommandVerdict.ALLOW

    def test_rm_f_regular_file(self, guard: SafetyGuard) -> None:
        result = guard.check("rm -f file.txt")
        assert result.verdict == CommandVerdict.ALLOW

    def test_validate_or_raise_allows(self, guard: SafetyGuard) -> None:
        guard.validate_or_raise("whoami")  # 예외 없이 통과
