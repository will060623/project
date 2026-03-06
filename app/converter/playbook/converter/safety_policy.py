"""Execution safety policy for playbook step controls."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class PolicyDecision:
    safety: str
    reason: str


class ExecutionSafetyPolicy:
    """Policy-driven safety classifier."""

    def __init__(self, policy_path: Path | None = None):
        app_root = Path(__file__).resolve().parents[3]
        self._policy_path = policy_path or (app_root / "policies" / "execution_policy.yaml")

        default_policy = {
            "default_safety": "risky",
            "harmless_techniques": [],
            "harmless_command_patterns": [],
            "blocked_command_patterns": [],
        }
        if self._policy_path.exists():
            loaded = yaml.safe_load(self._policy_path.read_text(encoding="utf-8")) or {}
            if isinstance(loaded, dict):
                default_policy.update(loaded)

        self._default_safety = str(default_policy.get("default_safety", "risky")).lower()
        self._harmless_techniques = {
            str(tid).strip().upper() for tid in default_policy.get("harmless_techniques", [])
        }
        self._harmless_patterns = [
            re.compile(str(pat), re.IGNORECASE)
            for pat in default_policy.get("harmless_command_patterns", [])
            if str(pat).strip()
        ]
        self._blocked_patterns = [
            re.compile(str(pat), re.IGNORECASE)
            for pat in default_policy.get("blocked_command_patterns", [])
            if str(pat).strip()
        ]

    @staticmethod
    def _normalize_technique(technique_id: str) -> str:
        return str(technique_id or "").strip().upper()

    def _is_blocked_command(self, command: str) -> bool:
        cmd = str(command or "")
        return any(pattern.search(cmd) for pattern in self._blocked_patterns)

    def _is_harmless_command(self, command: str) -> bool:
        cmd = str(command or "")
        return any(pattern.search(cmd) for pattern in self._harmless_patterns)

    def decide(
        self,
        *,
        technique_id: str,
        command: str,
        requested_safety: str | None,
    ) -> PolicyDecision:
        """Return final safety decision for a step."""
        requested = str(requested_safety or "").strip().lower()
        if requested == "blocked":
            return PolicyDecision("blocked", "requested=blocked")
        if self._is_blocked_command(command):
            return PolicyDecision("blocked", "blocked_command_pattern")
        if requested in {"harmless", "risky"}:
            return PolicyDecision(requested, "requested_explicit")

        normalized_tid = self._normalize_technique(technique_id)
        if normalized_tid in self._harmless_techniques:
            return PolicyDecision("harmless", "harmless_technique_allowlist")
        if self._is_harmless_command(command):
            return PolicyDecision("harmless", "harmless_command_pattern")
        return PolicyDecision(self._default_safety, "default_policy")
