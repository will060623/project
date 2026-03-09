"""
STEP 1-3: 시나리오 생성 및 저장 API
"""

import db
from converter.pipeline import run_pipeline
from fastapi import APIRouter, HTTPException
from llm.generator import DEFAULT_MODELS, DEFAULT_OLLAMA_HOST, generate_scenario
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api", tags=["scenario"])


class GenerateRequest(BaseModel):
    attack_type: str = Field(..., description="공격 유형 (예: Ransomware, APT, ...)")
    target_os: str = Field(default="Linux server (Ubuntu 22.04)")
    num_steps: int = Field(default=7, ge=3, le=15)
    generation_profile: str = Field(default="lab_safe")
    backend: str = Field(default="ollama")
    ollama_host: str = Field(default=DEFAULT_OLLAMA_HOST)
    ollama_model: str = Field(default=DEFAULT_MODELS["ollama"])
    groq_api_key: str | None = None


@router.post("/generate")
async def generate(req: GenerateRequest):
    """
    STEP 1+2: 사용자 입력 → LLM 호출 → DSL/Playbook 변환 → DB 저장
    → 시나리오 미리보기 반환
    """
    # STEP 2: LLM 시나리오 생성
    try:
        scenario_json = generate_scenario(
            scenario_type=req.attack_type,
            num_steps=req.num_steps,
            target_env=req.target_os,
            backend=req.backend,
            ollama_host=req.ollama_host,
            ollama_model=req.ollama_model,
            groq_api_key=req.groq_api_key,
            generation_profile=req.generation_profile,
        )
    except Exception as err:
        raise HTTPException(status_code=502, detail=f"LLM 호출 실패: {err}") from err

    # STEP 2→3: DSL + Playbook 변환
    try:
        dsl_dict, dsl_yaml, playbook_ir = run_pipeline(scenario_json, platform="linux")
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"변환 실패: {err}") from err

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
