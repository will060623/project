"""
STEP 4-5: 실행 승인 → 실행 → SSE 로그 스트리밍 → 결과 저장
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncGenerator
from datetime import datetime, timezone
from typing import Any

import db
from converter.pipeline import run_pipeline
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from services.execution_backend import ExecutionBackendError, get_execution_backend

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["execution"])


class ExecuteRequest(BaseModel):
    scenario_id: str


class ExecuteOptions(BaseModel):
    timeout: int = Field(default=300, ge=1, le=3600)
    cleanup: bool = True


class FileExecuteRequest(BaseModel):
    options: ExecuteOptions = Field(default_factory=ExecuteOptions)
    variables: dict[str, str] = Field(default_factory=dict)


def _event_to_sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


def _normalize_summary(raw_summary: Any) -> dict[str, Any]:
    if isinstance(raw_summary, dict):
        return raw_summary
    return {"value": raw_summary}


def _to_external_status(raw: Any) -> str:
    status = str(raw or "").strip().lower()
    if status == "completed":
        return "success"
    return status or "unknown"


def _to_iso8601(raw: Any) -> str | None:
    if isinstance(raw, datetime):
        value = raw
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    if raw is None:
        return None
    return str(raw)


def _duration_seconds(started_at: Any, finished_at: Any) -> float:
    if isinstance(started_at, datetime) and isinstance(finished_at, datetime):
        return max((finished_at - started_at).total_seconds(), 0.0)
    return 0.0


def _build_dashboard_steps(step_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    for row in step_results:
        steps.append(
            {
                "technique": row.get("technique_id") or row.get("step_ref") or "",
                "command": row.get("command", ""),
                "status": _to_external_status(row.get("status")),
                "output": row.get("stdout", ""),
                "error": row.get("stderr", ""),
                "executor": row.get("executor", "bash"),
            }
        )
    return steps


def _playbook_id_from_filename(filename: str) -> int:
    name = str(filename or "").strip()
    if not (name.startswith("db-playbook-") and (name.endswith(".yaml") or name.endswith(".yml"))):
        raise HTTPException(status_code=400, detail="지원되지 않는 playbook filename 형식")
    raw = name[len("db-playbook-") :]
    if raw.endswith(".yaml"):
        raw = raw[:-5]
    elif raw.endswith(".yml"):
        raw = raw[:-4]
    try:
        return int(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="유효하지 않은 playbook id") from exc


def _build_playbook_ir(run: dict[str, Any], scenario: dict[str, Any]) -> dict[str, Any]:
    """Run 시점에 고정된 Playbook 스냅샷을 로드한다."""
    playbook_id = run.get("playbook_id")
    if not playbook_id:
        raise HTTPException(status_code=400, detail="플레이북이 없습니다")

    snapshot = db.get_playbook_ir(int(playbook_id))
    if isinstance(snapshot, dict) and snapshot.get("steps"):
        return snapshot

    # legacy 데이터에 대한 임시 fallback (새로 생성되는 run은 스냅샷이 기본)
    raw_json = scenario.get("raw_json") or {}
    if not raw_json:
        raise HTTPException(status_code=400, detail="시나리오 원본 JSON 없음")

    try:
        _, _, playbook_ir = run_pipeline(raw_json, platform="linux")
        return playbook_ir
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"플레이북 재생성 실패: {exc}") from exc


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

    # 스냅샷 존재 확인 (legacy 행은 YAML 파싱 fallback 지원)
    snapshot = db.get_playbook_ir(int(playbook_id))
    if not snapshot:
        raise HTTPException(status_code=500, detail="플레이북 스냅샷을 찾을 수 없습니다")

    try:
        backend = get_execution_backend()
    except ExecutionBackendError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    run_id = db.create_run(
        req.scenario_id,
        int(playbook_id),
        status="pending",
        environment={
            "backend": backend.name,
            "state": "pending_stream",
            "mode": "app_backend",
        },
        triggered_by="dashboard",
    )
    return {"run_id": run_id, "status": "pending", "backend": backend.name}


@router.get("/execute/{run_id}/stream")
async def stream_execution(run_id: str):
    """
    STEP 4-5: SSE 실시간 로그 스트리밍
    연결되면 저장된 playbook 스냅샷 기준으로 실행 시작
    """
    run = db.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="실행 없음")

    scenario_id = run.get("scenario_id")
    scenario = db.get_scenario(scenario_id)
    if not scenario:
        raise HTTPException(status_code=404, detail="시나리오 없음")

    environment = run.get("environment") or {}
    backend_name = environment.get("backend") if isinstance(environment, dict) else None
    try:
        backend = get_execution_backend(backend_name)
    except ExecutionBackendError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    playbook_ir = _build_playbook_ir(run, scenario)

    async def event_generator() -> AsyncGenerator[str, None]:
        finished = False
        try:
            db.mark_run_running(run_id)

            async for event in backend.stream_events(run_id=run_id, playbook_ir=playbook_ir):
                event_type = event.get("type")

                if event_type == "step_result":
                    db.save_step_result(
                        run_id=run_id,
                        step_ref=event.get("step_ref", ""),
                        technique_id=event.get("technique_id"),
                        command=event.get("command", ""),
                        executor=event.get("executor", "bash"),
                        status=event.get("status", "failure"),
                        exit_code=event.get("exit_code"),
                        stdout=event.get("stdout", ""),
                        stderr=event.get("stderr", ""),
                        safety=event.get("safety", "risky"),
                        duration_ms=event.get("duration_ms", 0),
                    )

                elif event_type == "done":
                    db.finish_run(run_id, _normalize_summary(event.get("summary", {})))
                    finished = True

                elif event_type == "error":
                    message = str(
                        event.get("message") or event.get("error") or "unknown backend error"
                    )
                    db.fail_run(run_id, message, summary={"event": "error"})
                    finished = True

                yield _event_to_sse(event)
                await asyncio.sleep(0)

            if not finished:
                db.fail_run(
                    run_id,
                    "stream terminated before done event",
                    summary={"event": "incomplete"},
                )
                yield _event_to_sse(
                    {
                        "type": "error",
                        "message": "실행이 비정상 종료되었습니다 (done 이벤트 없음)",
                    }
                )

        except asyncio.CancelledError:
            # 클라이언트 연결 해제 시 이벤트 루프 취소를 그대로 전달한다.
            raise
        except Exception as exc:
            logger.exception("execution_stream_failed", extra={"run_id": run_id})
            try:
                db.fail_run(run_id, str(exc), summary={"event": "exception"})
            except Exception as db_exc:  # pragma: no cover - defensive guard
                logger.exception(
                    "execution_stream_fail_record_failed",
                    extra={"run_id": run_id, "error": str(db_exc)},
                )
            yield _event_to_sse({"type": "error", "message": f"실행 스트림 오류: {exc}"})
        finally:
            yield _event_to_sse({"type": "end"})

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


@router.get("/executions")
async def list_executions(
    status: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=200),
):
    """Dashboard 호환 실행 이력 API."""
    rows, total = db.list_runs_page(status=status, offset=offset, limit=limit)
    items = [
        {
            "exec_id": str(row.get("id")),
            "scenario": row.get("scenario_name") or row.get("scenario_id") or "unknown",
            "status": _to_external_status(row.get("status")),
            "started_at": _to_iso8601(row.get("started_at")),
            "finished_at": _to_iso8601(row.get("finished_at")),
            "step_count": int(row.get("step_count", 0) or 0),
        }
        for row in rows
    ]
    return {
        "items": items,
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(items) < total,
    }


@router.get("/status/{exec_id}")
async def get_execution_status(exec_id: str):
    """Dashboard 상세 페이지 호환 API."""
    run = db.get_run(exec_id)
    if not run:
        raise HTTPException(status_code=404, detail="실행 없음")

    scenario_name = run.get("scenario_id") or "unknown"
    scenario_id = run.get("scenario_id")
    if scenario_id:
        scenario = db.get_scenario(str(scenario_id))
        if scenario and scenario.get("name"):
            scenario_name = scenario["name"]

    started_at = run.get("started_at")
    finished_at = run.get("finished_at")
    step_results = run.get("step_results", [])
    if not isinstance(step_results, list):
        step_results = []

    return {
        "exec_id": str(run.get("id")),
        "scenario": scenario_name,
        "status": _to_external_status(run.get("status")),
        "started_at": _to_iso8601(started_at),
        "finished_at": _to_iso8601(finished_at),
        "total_duration_seconds": _duration_seconds(started_at, finished_at),
        "steps": _build_dashboard_steps(step_results),
    }


@router.get("/logs/{exec_id}")
async def get_execution_logs(exec_id: str):
    """Dashboard heatmap/로그 조회 호환 API."""
    status_view = await get_execution_status(exec_id)
    return {
        "exec_id": status_view["exec_id"],
        "scenario": status_view["scenario"],
        "status": status_view["status"],
        "started_at": status_view["started_at"],
        "finished_at": status_view["finished_at"],
        "steps": status_view["steps"],
    }


@router.get("/logs/{exec_id}/stream")
async def stream_execution_logs(exec_id: str):
    """Dashboard SSE 프록시가 사용하는 호환 스트림 엔드포인트."""
    return await stream_execution(exec_id)


@router.delete("/executions/{exec_id}")
async def cancel_execution(exec_id: str):
    """실행 취소 API."""
    run = db.get_run(exec_id)
    if not run:
        raise HTTPException(status_code=404, detail="실행 없음")

    cancelled = db.cancel_run(exec_id)
    if cancelled:
        return {"exec_id": exec_id, "status": "cancelled"}
    return {"exec_id": exec_id, "status": _to_external_status(run.get("status"))}


@router.get("/playbooks")
async def list_playbooks():
    """Dashboard playbook 페이지 호환 API."""
    rows = db.list_playbooks(limit=200)
    items = [
        {
            "filename": f"db-playbook-{int(row['id'])}.yaml",
            "scenario": row.get("scenario_name") or row.get("scenario_id") or "unknown",
            "step_count": int(row.get("step_count", 0) or 0),
        }
        for row in rows
    ]
    return {"playbooks": items, "total": len(items)}


@router.post("/playbooks/{filename}/execute")
async def execute_playbook_file(filename: str, req: FileExecuteRequest):
    """Dashboard playbook 실행 요청 호환 API."""
    playbook_id = _playbook_id_from_filename(filename)
    meta = db.get_playbook_meta(playbook_id)
    if not meta:
        raise HTTPException(status_code=404, detail="플레이북 없음")

    scenario_id = meta.get("scenario_id")
    if not scenario_id:
        raise HTTPException(status_code=500, detail="플레이북에 연결된 시나리오가 없습니다")

    try:
        backend = get_execution_backend()
    except ExecutionBackendError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    run_id = db.create_run(
        str(scenario_id),
        playbook_id,
        status="pending",
        environment={
            "backend": backend.name,
            "state": "pending_stream",
            "mode": "dashboard_playbook",
            "options": req.options.model_dump(),
        },
        triggered_by="dashboard",
    )
    return {"exec_id": run_id, "status": "pending", "backend": backend.name}
