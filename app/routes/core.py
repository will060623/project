"""Core integration endpoints (Phase C)."""

from __future__ import annotations

from typing import Any

import db
from converter.pipeline import run_pipeline
from core_contract import (
    CoreExecuteRequest,
    CoreScenarioRequest,
    to_internal_playbook,
    to_pipeline_scenario,
)
from fastapi import APIRouter, HTTPException
from services.execution_backend import ExecutionBackendError, get_execution_backend

router = APIRouter(prefix="/api/core", tags=["core"])


def _is_scenario_payload(payload: dict[str, Any]) -> bool:
    if "playbook" in payload or "tests" in payload:
        return False
    return isinstance(payload.get("scenario"), dict)


@router.post("/execute")
async def execute_from_core(payload: dict[str, Any]):
    """Ingest core payload and create a runnable execution run."""
    try:
        if _is_scenario_payload(payload):
            req = CoreScenarioRequest.model_validate(payload)
            scenario_json = to_pipeline_scenario(req)
            _, dsl_yaml, playbook_ir = run_pipeline(scenario_json, platform="linux")
            playbook_ir["source"] = "core_dsl_v1"
            playbook_ir["options"] = req.options.model_dump()
            playbook_ir["variables"] = req.variables
            source = "core_dsl_v1"
        else:
            req = CoreExecuteRequest.model_validate(payload)
            converted = to_internal_playbook(req)
            scenario_json = converted.scenario_json
            dsl_yaml = converted.dsl_yaml
            playbook_ir = converted.playbook_ir
            source = "core_adapter_v1"
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Core payload 변환 실패: {exc}") from exc

    try:
        scenario_id = db.save_scenario(
            scenario_json,
            dsl_yaml,
            playbook_ir,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Core payload 저장 실패: {exc}") from exc

    scenario = db.get_scenario(scenario_id)
    if not scenario:
        raise HTTPException(status_code=500, detail="저장된 시나리오를 조회할 수 없습니다")

    playbook_id = scenario.get("playbook_id")
    if not playbook_id:
        raise HTTPException(status_code=500, detail="저장된 플레이북을 조회할 수 없습니다")

    try:
        backend = get_execution_backend()
    except ExecutionBackendError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    run_id = db.create_run(
        scenario_id,
        int(playbook_id),
        status="pending",
        environment={
            "backend": backend.name,
            "state": "pending_stream",
            "mode": "core_import",
        },
        triggered_by="core",
    )

    return {
        "scenario_id": scenario_id,
        "run_id": run_id,
        "status": "pending",
        "backend": backend.name,
        "playbook_steps": len(playbook_ir.get("steps", [])),
        "source": source,
    }
