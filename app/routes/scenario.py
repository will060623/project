"""
STEP 1-3: 시나리오 생성 및 저장 API
"""
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import db
from llm.generator import generate_scenario, DEFAULT_OLLAMA_HOST, DEFAULT_MODELS
from converter.pipeline import run_pipeline

router = APIRouter(prefix="/api", tags=["scenario"])


class GenerateRequest(BaseModel):
    attack_type: str | None = Field(default=None, description="레거시 호환용 공격 유형")
    target_os: str = Field(default="Linux server (Ubuntu 22.04)")
    num_steps: int = Field(default=7, ge=3, le=15)
    backend: str = Field(default="ollama")
    ollama_host: str = Field(default=DEFAULT_OLLAMA_HOST)
    ollama_model: str = Field(default=DEFAULT_MODELS["ollama"])
    environment_profile: str = Field(default="docker_vulnerable")
    environment_facts: list[str] | dict[str, Any] = Field(default_factory=list)
    continue_from_scenario_id: str | None = None


@router.post("/generate")
async def generate(req: GenerateRequest):
    """
    STEP 1+2: 사용자 입력 → LLM 호출 → DSL/Playbook 변환 → DB 저장
    → 시나리오 미리보기 반환
    """
    execution_log = None
    source_run_id = None
    if req.continue_from_scenario_id:
        execution_log = db.get_latest_completed_run_for_scenario(req.continue_from_scenario_id)
        if execution_log:
            source_run_id = execution_log.get("id")

    # STEP 2: LLM 시나리오 생성
    try:
        scenario_json = generate_scenario(
            attack_hint=req.attack_type,
            num_steps=req.num_steps,
            target_env=req.target_os,
            backend=req.backend,
            ollama_host=req.ollama_host,
            ollama_model=req.ollama_model,
            environment_profile=req.environment_profile,
            environment_facts=req.environment_facts,
            execution_log=execution_log,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"LLM 호출 실패: {e}")

    # STEP 2→3: DSL + Playbook 변환
    try:
        dsl_dict, dsl_yaml, playbook_ir = run_pipeline(scenario_json, platform="linux")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"변환 실패: {e}")

    # STEP 3: DB 저장
    try:
        scenario_id = db.save_scenario(scenario_json, dsl_yaml, playbook_ir)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"DB 저장 실패: {e}")

    # 미리보기 응답
    return {
        "scenario_id":   scenario_id,
        "scenario_name": scenario_json.get("scenario_name"),
        "description":   scenario_json.get("description"),
        "goal":          scenario_json.get("goal"),
        "continued_from_scenario_id": req.continue_from_scenario_id,
        "continued_from_run_id": source_run_id,
        "environment_assessment": scenario_json.get("environment_assessment", {}),
        "docker_exploration": scenario_json.get("docker_exploration", {}),
        "log_analysis": scenario_json.get("log_analysis", {}),
        "steps": [
            {
                "step":        s.get("step"),
                "phase":       s.get("phase"),
                "tactic":      s.get("tactic"),
                "technique":   s.get("technique"),
                "target":      s.get("target"),
                "objective":   s.get("objective"),
                "expected_signal": s.get("expected_signal"),
                "fallback":    s.get("fallback"),
                "impact_scope": s.get("impact_scope"),
                "reasoning_link": s.get("reasoning_link"),
                "description": s.get("description"),
                "parameters":  s.get("parameters", {}),
            }
            for s in scenario_json.get("steps", [])
        ],
        "playbook_steps": len(playbook_ir.get("steps", [])),
        "mapped_steps":   playbook_ir.get("mapped_steps", 0),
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
