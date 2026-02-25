"""Execution Service — FastAPI 서버.

CLAUDE.md에 명시된 모든 API 엔드포인트를 구현한다:
- POST /api/execute: Playbook 실행
- GET /api/status/{exec_id}: 실행 상태 조회
- DELETE /api/executions/{exec_id}: 실행 중단
- GET /api/environments: 사용 가능한 환경 목록
- POST /api/environments/setup: 환경 생성
- DELETE /api/environments/{id}: 환경 삭제
- GET /api/logs/{exec_id}: 실행 로그 조회
- GET /api/logs/{exec_id}/stream: 실시간 로그 스트리밍 (SSE)
- GET /health: 서비스 상태
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import structlog
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from shared.exceptions import DockerError, SimulatorException
from shared.models import ExecuteRequest, ExecutionResult, ExecutionStatus

from orchestrator.execution_orchestrator import ExecutionOrchestrator

logger = structlog.get_logger(__name__)

app = FastAPI(
    title="Attack Simulator - Execution Service",
    description="MITRE ATT&CK 기반 공격 시나리오 실행 서비스",
    version="0.1.0",
)

orchestrator = ExecutionOrchestrator()

_EXEC_ID_RE = re.compile(r"^[a-f0-9\-]{1,64}\Z")
_SSE_MAX_ITERATIONS = 600  # SSE 스트리밍 최대 반복 (1초 간격 → 10분)


def _validate_exec_id(exec_id: str) -> None:
    """exec_id 형식을 검증한다."""
    if not _EXEC_ID_RE.match(exec_id):
        raise HTTPException(status_code=400, detail="잘못된 exec_id 형식")


# ── Health ──


@app.get("/health")
async def health() -> dict:
    """서비스 상태 확인."""
    return {
        "status": "ok",
        "service": "execution-service",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


# ── Execution ──


@app.post("/api/execute", response_model=ExecutionResult)
async def execute(request: ExecuteRequest) -> ExecutionResult:
    """Playbook을 실행한다."""
    logger.info("execute_request", scenario=request.playbook.scenario)
    try:
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(None, orchestrator.execute, request)
        return result
    except DockerError as e:
        logger.error("docker_error", error=str(e))
        raise HTTPException(status_code=503, detail="Docker 환경 오류가 발생했습니다.")
    except SimulatorException as e:
        logger.error("simulator_error", error=str(e))
        raise HTTPException(status_code=500, detail="실행 중 내부 오류가 발생했습니다.")
    except Exception as e:
        logger.error("unexpected_error", error=str(e), error_type=type(e).__name__)
        raise HTTPException(
            status_code=500,
            detail="예상치 못한 내부 오류가 발생했습니다.",
        )


@app.get("/api/status/{exec_id}", response_model=ExecutionResult)
async def get_status(exec_id: str) -> ExecutionResult:
    """실행 상태를 조회한다."""
    _validate_exec_id(exec_id)
    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(None, orchestrator.get_execution, exec_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"실행 ID를 찾을 수 없음: {exec_id}")
    return result


@app.delete("/api/executions/{exec_id}")
async def cancel_execution(exec_id: str) -> dict:
    """실행을 중단한다."""
    _validate_exec_id(exec_id)
    loop = asyncio.get_running_loop()
    cancel_result = await loop.run_in_executor(None, orchestrator.cancel_execution, exec_id)
    if cancel_result is None:
        raise HTTPException(status_code=404, detail=f"실행 ID를 찾을 수 없음: {exec_id}")
    if cancel_result == "completed":
        raise HTTPException(status_code=409, detail="이미 완료된 실행은 취소할 수 없습니다.")
    return {"exec_id": exec_id, "status": "cancelling", "message": "취소 요청이 전달되었습니다."}


# ── Environments ──


@app.get("/api/environments")
async def list_environments() -> dict:
    """사용 가능한 환경 목록을 조회한다."""
    try:
        loop = asyncio.get_running_loop()
        docker_running = await loop.run_in_executor(
            None, lambda: orchestrator.docker_executor.is_environment_running()
        )
    except Exception as e:
        logger.warning("environment_status_check_failed", error=str(e))
        docker_running = False

    return {
        "environments": [
            {
                "id": "docker-default",
                "type": "docker",
                "status": "running" if docker_running else "stopped",
                "containers": ["sim-attacker", "sim-victim"],
                "network": "attack-net",
            },
        ],
    }


@app.post("/api/environments/setup")
async def setup_environment() -> dict:
    """Docker 실행 환경을 생성/시작한다 (오케스트레이터 경유)."""
    try:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, orchestrator.setup_environment)
        return {"status": "started", "message": "Docker 환경이 시작되었습니다."}
    except DockerError as e:
        logger.error("docker_setup_error", error=str(e))
        raise HTTPException(status_code=503, detail="Docker 환경 시작 중 오류가 발생했습니다.")
    except Exception as e:
        logger.error("environment_setup_error", error=str(e))
        raise HTTPException(status_code=500, detail="환경 생성 중 내부 오류가 발생했습니다.")


@app.delete("/api/environments/{env_id}")
async def teardown_environment(env_id: str) -> dict:
    """환경을 삭제/정리한다 (오케스트레이터 경유)."""
    if env_id != "docker-default":
        raise HTTPException(status_code=404, detail=f"환경을 찾을 수 없음: {env_id}")
    try:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, orchestrator.teardown_environment)
        return {"status": "stopped", "message": "Docker 환경이 정리되었습니다."}
    except DockerError as e:
        # 활성 실행 메시지만 사용자에게 전달, 그 외는 일반 오류
        detail = str(e) if "활성 실행" in str(e) else "환경 정리 중 Docker 오류가 발생했습니다."
        status = 409 if "활성 실행" in str(e) else 503
        raise HTTPException(status_code=status, detail=detail)
    except Exception as e:
        logger.error("environment_teardown_error", error=str(e))
        raise HTTPException(status_code=500, detail="환경 정리 중 내부 오류가 발생했습니다.")


# ── Logs ──


@app.get("/api/logs/{exec_id}")
async def get_logs(exec_id: str) -> dict:
    """실행 로그를 조회한다."""
    _validate_exec_id(exec_id)
    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(None, orchestrator.get_execution, exec_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"실행 ID를 찾을 수 없음: {exec_id}")
    return {
        "exec_id": exec_id,
        "scenario": result.scenario,
        "status": result.status.value,
        "steps": [
            {
                "technique": s.technique,
                "command": s.command,
                "status": s.status.value,
                "output": s.output,
                "error": s.error,
                "duration_seconds": s.duration_seconds,
            }
            for s in result.steps
        ],
    }


@app.get("/api/logs/{exec_id}/stream")
async def stream_logs(exec_id: str) -> StreamingResponse:
    """실행 로그를 SSE로 실시간 스트리밍한다."""
    _validate_exec_id(exec_id)

    async def event_generator():
        prev_step_count = 0
        prev_status = None
        safe_id = exec_id.replace("\n", "").replace("\r", "")

        for _ in range(_SSE_MAX_ITERATIONS):  # 최대 10분 (1초 간격)
            loop = asyncio.get_running_loop()
            result = await loop.run_in_executor(
                None, orchestrator.get_execution, exec_id
            )
            if result is None:
                yield f"event: error\ndata: 실행 ID를 찾을 수 없음: {safe_id}\n\n"
                return

            # 새로운 step이 있으면 전송
            if len(result.steps) > prev_step_count:
                for step in result.steps[prev_step_count:]:
                    step_data = json.dumps(
                        {
                            "technique": step.technique,
                            "command": step.command,
                            "status": step.status.value,
                            "output": step.output,
                            "error": step.error,
                        },
                        ensure_ascii=False,
                    )
                    yield f"event: step\ndata: {step_data}\n\n"
                prev_step_count = len(result.steps)

            # 상태 변경 전송
            if result.status != prev_status:
                prev_status = result.status
                yield f"event: status\ndata: {result.status.value}\n\n"

            # 실행 완료 시 종료 (RUNNING이 아닌 모든 상태)
            if result.status != ExecutionStatus.RUNNING:
                yield f"event: done\ndata: {result.status.value}\n\n"
                return

            await asyncio.sleep(1)

        yield "event: timeout\ndata: 스트리밍 타임아웃\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
