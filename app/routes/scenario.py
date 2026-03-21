"""STEP 1-3: 시나리오 생성 및 저장 API."""

from enum import Enum
from typing import Any

import db
import requests
from config import EXECUTION_SERVICE_URL
from converter.pipeline import run_pipeline
from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from llm.generator import DEFAULT_MODELS, DEFAULT_OLLAMA_HOST, generate_scenario
from pydantic import BaseModel, Field

from shared.generation_contract import (
    AttackGoal,
    BinaryProtectionConfig,
    EnvironmentFact,
    EnvironmentProfile,
    GenerationContext,
    OptimizationTarget,
    WebSurfaceConfig,
    coerce_campaign_theme,
)

router = APIRouter(prefix="/api", tags=["scenario"])
_CONNECT_TIMEOUT_SEC = 5.0
_OBSERVE_TIMEOUT_SEC = 30.0


class _EnvironmentObservationError(RuntimeError):
    """Raised when execution-service environment observation fails."""


class GenerateRequest(BaseModel):
    attack_type: str = Field(..., description="공격 유형 (예: Ransomware, APT, ...)")
    campaign_theme: str | None = Field(
        default=None,
        description="상위 공격 테마. 미지정 시 attack_type을 그대로 사용한다.",
    )
    target_id: str | None = Field(
        default=None,
        description="실행 대상 ID (예: bof_privesc_demo, juice_shop_admin)",
    )
    target_os: str = Field(default="Linux server (Ubuntu 22.04)")
    num_steps: int = Field(default=7, ge=3, le=15)
    generation_profile: str = Field(default="lab_safe")
    attack_goal: AttackGoal = Field(default_factory=AttackGoal)
    environment_profile: EnvironmentProfile | None = Field(default=None)
    environment_facts: list[EnvironmentFact] = Field(default_factory=list)
    web_surface: WebSurfaceConfig = Field(default_factory=WebSurfaceConfig)
    binary_protections: BinaryProtectionConfig = Field(default_factory=BinaryProtectionConfig)
    must_validate: list[str] = Field(default_factory=list)
    optimization_target: OptimizationTarget = Field(default=OptimizationTarget.BALANCED)
    backend: str = Field(default="ollama")
    ollama_host: str = Field(default=DEFAULT_OLLAMA_HOST)
    ollama_model: str = Field(default=DEFAULT_MODELS["ollama"])
    groq_api_key: str | None = None

    def to_generation_context(self) -> GenerationContext:
        return GenerationContext(
            campaign_theme=coerce_campaign_theme(self.attack_type, self.campaign_theme),
            target_id=self.target_id,
            attack_goal=self.attack_goal,
            environment_profile=self.environment_profile,
            environment_facts=self.environment_facts,
            web_surface=self.web_surface,
            binary_protections=self.binary_protections,
            must_validate=self.must_validate,
            optimization_target=self.optimization_target,
        )


def _request_execution_service_json(
    method: str,
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    url = f"{EXECUTION_SERVICE_URL.rstrip('/')}{path}"
    try:
        response = requests.request(
            method=method,
            url=url,
            json=json_body,
            timeout=(_CONNECT_TIMEOUT_SEC, _OBSERVE_TIMEOUT_SEC),
        )
    except requests.RequestException as exc:
        raise _EnvironmentObservationError(f"execution-service request failed: {exc}") from exc

    if response.status_code >= 400:
        detail = response.text.strip()
        try:
            payload = response.json()
            if isinstance(payload, dict):
                detail = str(payload.get("detail") or payload.get("error") or payload)
        except ValueError:
            pass
        raise _EnvironmentObservationError(
            f"execution-service HTTP {response.status_code}: {detail or 'empty body'}"
        )

    try:
        payload = response.json()
    except ValueError as exc:
        raise _EnvironmentObservationError(
            f"execution-service returned non-JSON response: {response.text[:200]}"
        ) from exc
    if not isinstance(payload, dict):
        raise _EnvironmentObservationError("execution-service returned invalid JSON payload")
    return payload


def _is_docker_profile(profile: EnvironmentProfile | None) -> bool:
    return profile in {
        EnvironmentProfile.DOCKER_VULNERABLE,
        EnvironmentProfile.DOCKER_DEFENDED,
    }


async def _hydrate_generation_context_with_observed_environment(
    generation_context: GenerationContext,
) -> GenerationContext:
    requested_web_surface = generation_context.web_surface.as_dict()
    requested_binary_protections = generation_context.binary_protections.as_dict()
    profile = generation_context.environment_profile
    target_id = generation_context.target_id

    if profile is None and not target_id:
        if requested_web_surface or requested_binary_protections:
            raise HTTPException(
                status_code=422,
                detail="web_surface 또는 binary_protections를 지정하려면 environment_profile이 필요합니다.",
            )
        return generation_context

    if profile is not None and not _is_docker_profile(profile) and not target_id:
        return generation_context

    setup_payload: dict[str, Any] = {}
    if profile is not None:
        setup_payload["profile"] = profile.value
    if target_id:
        setup_payload["target_id"] = target_id
    if requested_web_surface:
        setup_payload["web_surface"] = requested_web_surface
    if requested_binary_protections:
        setup_payload["binary_protections"] = requested_binary_protections

    try:
        setup_response = await run_in_threadpool(
            _request_execution_service_json,
            "POST",
            "/api/environments/setup",
            json_body=setup_payload,
        )
    except _EnvironmentObservationError as exc:
        raise HTTPException(status_code=503, detail=f"환경 관측 실패: {exc}") from exc

    observed_facts_raw = setup_response.get("facts") or []
    observed_facts = [
        EnvironmentFact.model_validate(item)
        for item in observed_facts_raw
        if isinstance(item, dict)
    ]

    observed_web_surface = WebSurfaceConfig.model_validate(
        setup_response.get("web_surface") or requested_web_surface
    )
    observed_binary_raw: dict[str, Any] = {}
    if isinstance(setup_response.get("binary_protections"), dict):
        observed_binary_raw = dict(
            setup_response["binary_protections"].get("observed") or {}  # type: ignore[index]
        )
    observed_binary_protections = BinaryProtectionConfig.model_validate(
        observed_binary_raw or requested_binary_protections
    )

    return generation_context.model_copy(
        update={
            "environment_facts": observed_facts,
            "web_surface": observed_web_surface,
            "binary_protections": observed_binary_protections,
        }
    )


def _build_generation_metadata(
    *,
    generation_context: GenerationContext,
    generation_profile: str,
    target_os: str,
) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "campaign_theme": generation_context.campaign_theme,
        "generation_profile": generation_profile,
        "target_os": target_os,
        "attack_goal": generation_context.attack_goal.model_dump(mode="json"),
        "environment_facts": [
            fact.model_dump(mode="json") for fact in generation_context.environment_facts
        ],
        "web_surface": generation_context.web_surface.model_dump(mode="json", exclude_none=True),
        "binary_protections": generation_context.binary_protections.model_dump(
            mode="json", exclude_none=True
        ),
        "must_validate": list(generation_context.must_validate),
        "optimization_target": generation_context.optimization_target.value,
    }
    if generation_context.target_id is not None:
        metadata["target_id"] = generation_context.target_id
    if generation_context.environment_profile is not None:
        metadata["environment_profile"] = generation_context.environment_profile.value
    return metadata


def _attach_generation_metadata(
    *,
    scenario_json: dict[str, Any],
    playbook_ir: dict[str, Any],
    generation_context: GenerationContext,
    generation_profile: str,
    target_os: str,
) -> None:
    metadata = _build_generation_metadata(
        generation_context=generation_context,
        generation_profile=generation_profile,
        target_os=target_os,
    )
    scenario_json["generation_context"] = metadata
    playbook_metadata = dict(playbook_ir.get("metadata") or {})
    playbook_metadata.update(metadata)
    playbook_ir["metadata"] = playbook_metadata
    if "environment_profile" in metadata:
        playbook_ir["environment_profile"] = metadata["environment_profile"]


def _coerce_enum_value(enum_cls: type[Enum], raw_value: Any) -> str | None:
    if raw_value in (None, ""):
        return None
    try:
        return enum_cls(raw_value).value
    except ValueError:
        return None


def _extract_generation_metadata(result: dict[str, Any]) -> dict[str, Any]:
    metadata: dict[str, Any] = {}

    raw_json = result.get("raw_json")
    if isinstance(raw_json, dict):
        raw_metadata = raw_json.get("generation_context")
        if isinstance(raw_metadata, dict):
            metadata.update(raw_metadata)

    playbook_id = result.get("playbook_id")
    if playbook_id:
        playbook_ir = db.get_playbook_ir(int(playbook_id))
        if isinstance(playbook_ir, dict):
            playbook_metadata = playbook_ir.get("metadata")
            if isinstance(playbook_metadata, dict):
                for key, value in playbook_metadata.items():
                    metadata.setdefault(key, value)
            metadata.setdefault("mapped_steps", playbook_ir.get("mapped_steps", 0))
            metadata.setdefault("playbook_steps", len(playbook_ir.get("steps", [])))

    environment_facts = [
        fact.model_dump(mode="json")
        for item in metadata.get("environment_facts") or []
        if isinstance(item, dict)
        for fact in [EnvironmentFact.model_validate(item)]
    ]
    web_surface = WebSurfaceConfig.model_validate(metadata.get("web_surface") or {}).model_dump(
        mode="json",
        exclude_none=True,
    )
    binary_protections = BinaryProtectionConfig.model_validate(
        metadata.get("binary_protections") or {}
    ).model_dump(
        mode="json",
        exclude_none=True,
    )
    attack_goal = AttackGoal.model_validate(metadata.get("attack_goal") or {}).model_dump(
        mode="json"
    )
    environment_profile = _coerce_enum_value(
        EnvironmentProfile,
        metadata.get("environment_profile"),
    )
    optimization_target = _coerce_enum_value(
        OptimizationTarget,
        metadata.get("optimization_target"),
    )

    must_validate_raw = metadata.get("must_validate") or []
    must_validate = [str(item) for item in must_validate_raw if str(item).strip()]

    return {
        "campaign_theme": metadata.get("campaign_theme"),
        "target_id": metadata.get("target_id"),
        "generation_profile": metadata.get("generation_profile"),
        "target_os": metadata.get("target_os"),
        "attack_goal": attack_goal,
        "environment_profile": environment_profile,
        "environment_facts": environment_facts,
        "web_surface": web_surface,
        "binary_protections": binary_protections,
        "must_validate": must_validate,
        "optimization_target": optimization_target,
        "mapped_steps": int(metadata.get("mapped_steps") or 0),
        "playbook_steps": int(metadata.get("playbook_steps") or 0),
    }


@router.post("/generate")
async def generate(req: GenerateRequest):
    """
    STEP 1+2: 사용자 입력 → LLM 호출 → DSL/Playbook 변환 → DB 저장
    → 시나리오 미리보기 반환
    """
    # STEP 2: LLM 시나리오 생성
    try:
        generation_context = await _hydrate_generation_context_with_observed_environment(
            req.to_generation_context()
        )
        scenario_json = generate_scenario(
            scenario_type=generation_context.campaign_theme,
            num_steps=req.num_steps,
            target_env=req.target_os,
            backend=req.backend,
            ollama_host=req.ollama_host,
            ollama_model=req.ollama_model,
            groq_api_key=req.groq_api_key,
            generation_profile=req.generation_profile,
            generation_context=generation_context,
        )
    except Exception as err:
        raise HTTPException(status_code=502, detail=f"LLM 호출 실패: {err}") from err

    # STEP 2→3: DSL + Playbook 변환
    try:
        dsl_dict, dsl_yaml, playbook_ir = run_pipeline(scenario_json, platform="linux")
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"변환 실패: {err}") from err
    _attach_generation_metadata(
        scenario_json=scenario_json,
        playbook_ir=playbook_ir,
        generation_context=generation_context,
        generation_profile=req.generation_profile,
        target_os=req.target_os,
    )

    # STEP 3: DB 저장
    try:
        scenario_id = db.save_scenario(scenario_json, dsl_yaml, playbook_ir)
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"DB 저장 실패: {err}") from err

    # 미리보기 응답
    return {
        "scenario_id": scenario_id,
        "scenario_name": scenario_json.get("scenario_name"),
        "description": scenario_json.get("description"),
        "campaign_theme": generation_context.campaign_theme,
        "target_id": generation_context.target_id,
        "attack_goal": generation_context.attack_goal.model_dump(mode="json"),
        "environment_profile": (
            generation_context.environment_profile.value
            if generation_context.environment_profile is not None
            else None
        ),
        "web_surface": generation_context.web_surface.model_dump(mode="json", exclude_none=True),
        "binary_protections": generation_context.binary_protections.model_dump(
            mode="json",
            exclude_none=True,
        ),
        "environment_facts": [
            fact.model_dump(mode="json") for fact in generation_context.environment_facts
        ],
        "must_validate": generation_context.must_validate,
        "steps": [
            {
                "step": s.get("step"),
                "tactic": s.get("tactic"),
                "technique": s.get("technique"),
                "description": s.get("description"),
                "parameters": s.get("parameters", {}),
            }
            for s in scenario_json.get("steps", [])
        ],
        "playbook_steps": len(playbook_ir.get("steps", [])),
        "mapped_steps": playbook_ir.get("mapped_steps", 0),
    }


@router.get("/scenarios")
async def list_scenarios():
    """저장된 시나리오 목록."""
    return db.list_scenarios()


@router.get("/scenarios/{scenario_id}")
async def get_scenario(scenario_id: str):
    """시나리오 상세 + 스텝 목록."""
    result = db.get_scenario(scenario_id)
    if not result:
        raise HTTPException(status_code=404, detail="시나리오 없음")
    result.update(_extract_generation_metadata(result))
    return result
