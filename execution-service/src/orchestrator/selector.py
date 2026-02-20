"""실행 환경 자동 선택 로직 (Docker vs VM)."""

from __future__ import annotations

import re

from shared.models import ExecutionMode

# VM 필수 Technique ID
VM_REQUIRED_TECHNIQUES: set[str] = {
    "T1068",  # 커널 익스플로잇
    "T1542",  # Pre-OS Boot / 부트킷
    "T1014",  # Rootkit
    "T1599",  # Network Boundary Bridging
    "T1601",  # Modify System Image / 펌웨어
}

# VM 권장 키워드
VM_KEYWORDS: list[re.Pattern[str]] = [
    re.compile(r"\b" + kw + r"\b", re.IGNORECASE)
    for kw in [
        "kernel", "rootkit", "bootkit", "driver", "hypervisor",
        "firmware", "bios", "uefi", "insmod", "modprobe", "kexec",
    ]
]


def select_execution_mode(
    technique: str,
    command: str,
    explicit_mode: ExecutionMode | None = None,
) -> ExecutionMode:
    """공격 단계에 적합한 실행 모드를 선택한다.

    선택 우선순위:
      1. 명시적 지정 (execution_mode 필드) → 그대로 사용
      2. Technique ID 기반 → VM 필수 목록에 있으면 VM
      3. 명령어 키워드 기반 → VM 키워드 포함이면 VM
      4. 기본값 → Docker

    Args:
        technique: MITRE ATT&CK Technique ID.
        command: 실행할 명령어 문자열.
        explicit_mode: 명시적으로 지정된 실행 모드.

    Returns:
        선택된 ExecutionMode.
    """
    # 1) 명시적 지정 (AUTO는 자동 선택이므로 fall-through)
    if explicit_mode is not None and explicit_mode != ExecutionMode.AUTO:
        return explicit_mode

    # 2) Technique ID 기반
    base_technique = technique.split(".")[0]
    if base_technique in VM_REQUIRED_TECHNIQUES:
        return ExecutionMode.VM

    # 3) 명령어 키워드 기반
    for pattern in VM_KEYWORDS:
        if pattern.search(command):
            return ExecutionMode.VM

    # 4) 기본값
    return ExecutionMode.DOCKER
