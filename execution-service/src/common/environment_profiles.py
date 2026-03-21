"""Environment profile loading and fact projection."""

from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, cast

import yaml  # type: ignore[import-untyped]

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from shared.exceptions import SimulatorException
from shared.generation_contract import (
    AslrLevel,
    BinaryProtectionConfig,
    EnvironmentProfile,
    ToggleState,
    WebSurfaceConfig,
)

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
        "web_surface",
        "binary_protections",
        "known_secret_paths",
        "restricted_paths",
        "allowed_impact_scope",
    }
    missing = sorted(key for key in required_keys if key not in data)
    if missing:
        raise EnvironmentProfileError(f"profile 필수 필드 누락: {canonical}: {', '.join(missing)}")
    return data


def _coerce_web_surface(raw: dict[str, Any] | None) -> WebSurfaceConfig:
    return WebSurfaceConfig.model_validate(raw or {})


def _coerce_binary_protections(raw: dict[str, Any] | None) -> BinaryProtectionConfig:
    return BinaryProtectionConfig.model_validate(raw or {})


def default_web_surface(profile: str) -> WebSurfaceConfig:
    data = load_environment_profile(profile)
    return _coerce_web_surface(cast(dict[str, Any], data.get("web_surface") or {}))


def default_binary_protections(profile: str) -> BinaryProtectionConfig:
    data = load_environment_profile(profile)
    return _coerce_binary_protections(cast(dict[str, Any], data.get("binary_protections") or {}))


def resolve_environment_configuration(
    profile: str,
    *,
    web_surface: WebSurfaceConfig | None = None,
    binary_protections: BinaryProtectionConfig | None = None,
) -> dict[str, Any]:
    data = load_environment_profile(profile)
    runtime = str(data["runtime"])

    merged_web = default_web_surface(profile).model_copy(
        update=(web_surface.model_dump(exclude_none=True) if web_surface is not None else {})
    )
    merged_binary = default_binary_protections(profile).model_copy(
        update=(
            binary_protections.model_dump(exclude_none=True)
            if binary_protections is not None
            else {}
        )
    )

    if runtime == "docker" and merged_binary.aslr not in (None, AslrLevel.FULL):
        raise EnvironmentProfileError("Docker runtime does not support ASLR overrides")

    if runtime == "docker" and merged_binary.aslr is None:
        merged_binary.aslr = AslrLevel.FULL

    if runtime == "vm" and merged_web.cgi_enabled not in (None, False):
        raise EnvironmentProfileError("VM runtime does not support CGI overrides")

    return {
        "profile": data["id"],
        "runtime": runtime,
        "posture": data["posture"],
        "description": data["description"],
        "web_surface": merged_web,
        "binary_protections": merged_binary,
        "known_secret_paths": list(data.get("known_secret_paths") or []),
        "restricted_paths": list(data.get("restricted_paths") or []),
        "allowed_impact_scope": list(data.get("allowed_impact_scope") or []),
    }


def environment_facts_from_profile(profile: str) -> list[dict[str, Any]]:
    """Project profile configuration into generation-ready environment facts."""

    resolved = resolve_environment_configuration(profile)
    web_surface = cast(WebSurfaceConfig, resolved["web_surface"])
    binary = cast(BinaryProtectionConfig, resolved["binary_protections"])
    facts: list[dict[str, Any]] = [
        {
            "key": "environment_profile",
            "value": resolved["profile"],
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "runtime",
            "value": resolved["runtime"],
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "cgi_enabled",
            "value": bool(web_surface.cgi_enabled),
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "ssh_password_auth",
            "value": bool(web_surface.ssh_password_auth),
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "ssh_root_login",
            "value": bool(web_surface.ssh_root_login),
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "aslr",
            "value": binary.aslr.value if binary.aslr is not None else AslrLevel.FULL.value,
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "nx",
            "value": (binary.nx.value if binary.nx is not None else ToggleState.ON.value),
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "stack_canary",
            "value": binary.stack_canary.value if binary.stack_canary is not None else "off",
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "pie",
            "value": binary.pie.value if binary.pie is not None else ToggleState.OFF.value,
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "relro",
            "value": binary.relro.value if binary.relro is not None else "off",
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "known_secret_paths",
            "value": resolved["known_secret_paths"],
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "restricted_paths",
            "value": resolved["restricted_paths"],
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "allowed_impact_scope",
            "value": resolved["allowed_impact_scope"],
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "target_binary_path",
            "value": "/opt/attack-sim/targets/bin/bof_privesc",
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "bof_service_port",
            "value": 31337,
            "source": "setup",
            "confidence": "observed",
        },
    ]
    return facts
