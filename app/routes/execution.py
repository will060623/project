"""
STEP 4-5: 실행 승인 → 실행 → SSE 로그 스트리밍 → 결과 저장
"""
import json
import asyncio
from typing import AsyncGenerator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

import db
from executor.local_executor import execute_playbook
from converter.pipeline import run_pipeline

router = APIRouter(prefix="/api", tags=["execution"])


class ExecuteRequest(BaseModel):
    scenario_id: str


@router.post("/execute")
async def start_execution(req: ExecuteRequest):
    """
    STEP 4: 실행 승인 → run_id 발급
    실제 실행은 /execute/{run_id}/stream SSE 연결 시 시작
    """
    scenario = db.get_scenario(req.scenario_id)
    if not scenario:
        raise HTTPException(status_code=404, detail="시나리오 없음")

    playbook_id = scenario.get("playbook_id")
    if not playbook_id:
        raise HTTPException(status_code=400, detail="플레이북이 없습니다")

    run_id = db.create_run(req.scenario_id, playbook_id)
    return {"run_id": run_id, "status": "pending"}


@router.get("/execute/{run_id}/stream")
async def stream_execution(run_id: str):
    """
    STEP 4-5: SSE 실시간 로그 스트리밍
    연결되면 플레이북 재구성 후 실행 시작
    """
    # run 정보로 playbook 재구성
    run = db.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="실행 없음")

    scenario_id = run.get("scenario_id")
    scenario    = db.get_scenario(scenario_id)
    if not scenario:
        raise HTTPException(status_code=404, detail="시나리오 없음")

    # raw_json으로 playbook IR 재생성
    raw_json = scenario.get("raw_json") or {}
    if not raw_json:
        raise HTTPException(status_code=400, detail="시나리오 원본 JSON 없음")

    try:
        _, _, playbook_ir = run_pipeline(raw_json, platform="linux")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"플레이북 재생성 실패: {e}")

    async def event_generator() -> AsyncGenerator[str, None]:
        loop      = asyncio.get_event_loop()
        collected = []

        def _run_sync():
            return list(execute_playbook(playbook_ir))

        events = await loop.run_in_executor(None, _run_sync)

        for event in events:
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

            if event.get("type") == "step_result":
                # DB에 스텝 결과 저장
                try:
                    db.save_step_result(
                        run_id         = run_id,
                        step_ref       = event["step_ref"],
                        technique_id   = event.get("technique_id"),
                        command        = event.get("command", ""),
                        executor       = event.get("executor", "bash"),
                        status         = event["status"],
                        exit_code      = event.get("exit_code"),
                        stdout         = event.get("stdout", ""),
                        stderr         = event.get("stderr", ""),
                        safety         = event.get("safety", "risky"),
                        duration_ms    = event.get("duration_ms", 0),
                    )
                except Exception:
                    pass
                collected.append(event)

            elif event.get("type") == "done":
                # 최종 결과 DB 저장
                try:
                    db.finish_run(run_id, event.get("summary", {}))
                except Exception:
                    pass

            await asyncio.sleep(0)  # 이벤트 루프에 제어권 반환

        yield f"data: {json.dumps({'type': 'end'}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/execute/{run_id}/result")
async def get_result(run_id: str):
    """STEP 5: 실행 결과 조회."""
    result = db.get_run(run_id)
    if not result:
        raise HTTPException(status_code=404, detail="실행 없음")
    return result


@router.get("/runs")
async def list_runs():
    """실행 이력 목록."""
    return db.list_runs()
