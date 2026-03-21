"""Target catalog loading and validation."""

from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from shared.exceptions import SimulatorException
from shared.generation_contract import BinaryProtectionConfig, WebSurfaceConfig

TARGET_DIR = Path(__file__).resolve().parents[2] / "config" / "targets"
DEFAULT_DOCKER_TARGET_ID = "bof_privesc_demo"


class TargetCatalogError(SimulatorException):
    """Raised when a target spec cannot be resolved or validated."""


def normalize_target_id(target_id: str | None, runtime: str = "docker") -> str:
    normalized = str(target_id or "").strip().lower().replace("-", "_")
    if not normalized:
        if runtime == "docker":
            return DEFAULT_DOCKER_TARGET_ID
        raise TargetCatalogError(f"지원하지 않는 {runtime} 기본 target")
    aliases = {
        "bof": "bof_privesc_demo",
        "bof_demo": "bof_privesc_demo",
        "bof_privesc": "bof_privesc_demo",
        "juice_shop": "juice_shop_admin",
        "juice_shop_admin": "juice_shop_admin",
    }
    return aliases.get(normalized, normalized)


@lru_cache(maxsize=16)
def load_target_spec(target_id: str) -> dict[str, Any]:
    canonical = normalize_target_id(target_id)
    path = TARGET_DIR / f"{canonical}.yaml"
    if not path.exists():
        raise TargetCatalogError(f"target 파일을 찾을 수 없음: {canonical}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception as exc:  # pragma: no cover - defensive guard
        raise TargetCatalogError(f"target 로드 실패: {canonical}: {exc}") from exc

    required = {"id", "runtime", "target_type", "source_type", "description", "supported_goals"}
    missing = sorted(key for key in required if key not in data)
    if missing:
        raise TargetCatalogError(f"target 필수 필드 누락: {canonical}: {', '.join(missing)}")
    return data


def resolve_target_configuration(target_id: str | None, runtime: str = "docker") -> dict[str, Any]:
    canonical = normalize_target_id(target_id, runtime=runtime)
    spec = load_target_spec(canonical)
    if str(spec.get("runtime")) != runtime:
        raise TargetCatalogError(f"target {canonical} 는 {runtime} runtime과 호환되지 않음")
    return dict(spec)


def validate_target_request(
    spec: dict[str, Any],
    *,
    web_surface: WebSurfaceConfig | None = None,
    binary_protections: BinaryProtectionConfig | None = None,
) -> None:
    web_requested = bool((web_surface or WebSurfaceConfig()).model_dump(exclude_none=True))
    binary_requested = bool(
        (binary_protections or BinaryProtectionConfig()).model_dump(exclude_none=True)
    )
    if web_requested and not bool(spec.get("supports_web_surface_overrides", True)):
        raise TargetCatalogError(
            f"target {spec['id']} 는 web_surface override를 지원하지 않습니다."
        )
    if binary_requested and not bool(spec.get("supports_binary_protection_overrides", True)):
        raise TargetCatalogError(
            f"target {spec['id']} 는 binary protection override를 지원하지 않습니다."
        )


def target_facts_from_spec(target_id: str | None, runtime: str = "docker") -> list[dict[str, Any]]:
    spec = resolve_target_configuration(target_id, runtime=runtime)
    facts: list[dict[str, Any]] = [
        {
            "key": "target_id",
            "value": spec["id"],
            "source": "setup",
            "confidence": "observed",
        },
        {
            "key": "target_type",
            "value": spec["target_type"],
            "source": "setup",
            "confidence": "observed",
        },
    ]
    if spec.get("default_entry_url"):
        facts.append(
            {
                "key": "target_base_url",
                "value": spec["default_entry_url"],
                "source": "setup",
                "confidence": "observed",
            }
        )
    for key, value in dict(spec.get("facts") or {}).items():
        facts.append(
            {
                "key": str(key),
                "value": value,
                "source": "setup",
                "confidence": "observed",
            }
        )
    return facts
