"""Environment profile loading and fact projection."""

from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from shared.exceptions import SimulatorException
from shared.generation_contract import EnvironmentProfile

PROFILE_DIR = Path(__file__).resolve().parents[2] / "config" / "environment_profiles"

DEFAULT_DOCKER_PROFILE = EnvironmentProfile.DOCKER_VULNERABLE
DEFAULT_VM_PROFILE = EnvironmentProfile.VM_VULNERABLE


class EnvironmentProfileError(SimulatorException):
    """Raised when an environment profile cannot be loaded or validated."""


def normalize_environment_profile(profile: str | None, runtime: str = "docker") -> str:
    """Normalize caller-provided profile names into canonical values."""

    normalized = str(profile or "").strip().lower().replace("-", "_")
    if not normalized:
        return DEFAULT_DOCKER_PROFILE.value if runtime == "docker" else DEFAULT_VM_PROFILE.value

    aliases = {
        "docker": EnvironmentProfile.DOCKER_VULNERABLE.value,
        "docker_default": EnvironmentProfile.DOCKER_VULNERABLE.value,
        "baseline_vulnerable": EnvironmentProfile.DOCKER_VULNERABLE.value
        if runtime == "docker"
        else EnvironmentProfile.VM_VULNERABLE.value,
        "docker_vulnerable": EnvironmentProfile.DOCKER_VULNERABLE.value,
        "docker_defended": EnvironmentProfile.DOCKER_DEFENDED.value,
        "vm": EnvironmentProfile.VM_VULNERABLE.value,
        "vm_default": EnvironmentProfile.VM_VULNERABLE.value,
        "vm_vulnerable": EnvironmentProfile.VM_VULNERABLE.value,
        "vm_defended": EnvironmentProfile.VM_DEFENDED.value,
    }
    candidate = aliases.get(normalized, normalized)

    valid_for_runtime = {
        "docker": {
            EnvironmentProfile.DOCKER_VULNERABLE.value,
            EnvironmentProfile.DOCKER_DEFENDED.value,
        },
        "vm": {
            EnvironmentProfile.VM_VULNERABLE.value,
            EnvironmentProfile.VM_DEFENDED.value,
        },
    }
    if candidate not in valid_for_runtime[runtime]:
        raise EnvironmentProfileError(f"지원하지 않는 {runtime} profile: {profile}")
    return candidate


@lru_cache(maxsize=16)
def load_environment_profile(profile: str) -> dict[str, Any]:
    """Load and minimally validate an environment profile YAML."""

    try:
        canonical = normalize_environment_profile(profile, runtime="docker")
    except EnvironmentProfileError:
        canonical = normalize_environment_profile(profile, runtime="vm")
    path = PROFILE_DIR / f"{canonical}.yaml"
    if not path.exists():
        raise EnvironmentProfileError(f"profile 파일을 찾을 수 없음: {canonical}")

    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception as exc:  # pragma: no cover - defensive path
        raise EnvironmentProfileError(f"profile 로드 실패: {canonical}: {exc}") from exc

    required_keys = {
        "id",
        "runtime",
        "posture",
        "description",
        "toggles",
        "known_secret_paths",
        "restricted_paths",
        "allowed_impact_scope",
    }
    missing = sorted(key for key in required_keys if key not in data)
    if missing:
        raise EnvironmentProfileError(f"profile 필수 필드 누락: {canonical}: {', '.join(missing)}")
    return data


def environment_facts_from_profile(profile: str) -> list[dict[str, Any]]:
    """Project profile configuration into generation-ready environment facts."""

    data = load_environment_profile(profile)
    toggles = dict(data.get("toggles") or {})
    facts: list[dict[str, Any]] = [
        {
            "key": "environment_profile",
            "value": data["id"],
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "runtime",
            "value": data["runtime"],
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "cgi_enabled",
            "value": bool(toggles.get("cgi_enabled", False)),
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "ssh_password_auth",
            "value": bool(toggles.get("ssh_password_auth", False)),
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "ssh_root_login",
            "value": bool(toggles.get("ssh_root_login", False)),
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "sudo_nopasswd_commands",
            "value": list(toggles.get("sudo_nopasswd_commands") or []),
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "known_secret_paths",
            "value": list(data.get("known_secret_paths") or []),
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "restricted_paths",
            "value": list(data.get("restricted_paths") or []),
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "allowed_impact_scope",
            "value": list(data.get("allowed_impact_scope") or []),
            "source": "setup",
            "confidence": "observed",
        },
    ]
    return facts
