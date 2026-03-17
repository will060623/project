"""STEP 1-3: 시나리오 생성 및 저장 API."""

from typing import Any

import db
from converter.pipeline import run_pipeline
from fastapi import APIRouter, HTTPException
from llm.generator import DEFAULT_MODELS, DEFAULT_OLLAMA_HOST, generate_scenario
from pydantic import BaseModel, Field

from shared.generation_contract import (
    AttackGoal,
    EnvironmentFact,
    EnvironmentProfile,
    GenerationContext,
    OptimizationTarget,
    coerce_campaign_theme,
)

router = APIRouter(prefix="/api", tags=["scenario"])


class GenerateRequest(BaseModel):
    attack_type: str = Field(..., description="공격 유형 (예: Ransomware, APT, ...)")
    campaign_theme: str | None = Field(
        default=None,
        description="상위 공격 테마. 미지정 시 attack_type을 그대로 사용한다.",
    )
    target_os: str = Field(default="Linux server (Ubuntu 22.04)")
    num_steps: int = Field(default=7, ge=3, le=15)
    generation_profile: str = Field(default="lab_safe")
    attack_goal: AttackGoal = Field(default_factory=AttackGoal)
    environment_profile: EnvironmentProfile | None = Field(default=None)
    environment_facts: list[EnvironmentFact] = Field(default_factory=list)
    must_validate: list[str] = Field(default_factory=list)
    optimization_target: OptimizationTarget = Field(default=OptimizationTarget.BALANCED)
    backend: str = Field(default="ollama")
    ollama_host: str = Field(default=DEFAULT_OLLAMA_HOST)
    ollama_model: str = Field(default=DEFAULT_MODELS["ollama"])
    groq_api_key: str | None = None

    def to_generation_context(self) -> GenerationContext:
        return GenerationContext(
            campaign_theme=coerce_campaign_theme(self.attack_type, self.campaign_theme),
            attack_goal=self.attack_goal,
            environment_profile=self.environment_profile,
            environment_facts=self.environment_facts,
            must_validate=self.must_validate,
            optimization_target=self.optimization_target,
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
        "must_validate": list(generation_context.must_validate),
        "optimization_target": generation_context.optimization_target.value,
    }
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


@router.post("/generate")
async def generate(req: GenerateRequest):
    """
    STEP 1+2: 사용자 입력 → LLM 호출 → DSL/Playbook 변환 → DB 저장
    → 시나리오 미리보기 반환
    """
    # STEP 2: LLM 시나리오 생성
    try:
        generation_context = req.to_generation_context()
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
        "attack_goal": generation_context.attack_goal.model_dump(mode="json"),
        "environment_profile": (
            generation_context.environment_profile.value
            if generation_context.environment_profile is not None
            else None
        ),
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
    return result
