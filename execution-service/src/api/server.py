"""Execution Service — FastAPI 서버.

CLAUDE.md에 명시된 모든 API 엔드포인트를 구현한다:
- POST /api/execute: Playbook 실행
- POST /api/execute/async: Playbook 비동기 실행 시작
- GET /api/executions: 실행 이력 목록 조회 (페이지네이션/필터)
- GET /api/status/{exec_id}: 실행 상태 조회
- DELETE /api/executions/{exec_id}: 실행 중단
- GET /api/environments: 사용 가능한 환경 목록
- POST /api/environments/setup: 환경 생성
- DELETE /api/environments/{id}: 환경 삭제
- GET /api/logs/{exec_id}: 실행 로그 조회
- GET /api/logs/{exec_id}/stream: 실시간 로그 스트리밍 (SSE)
- GET /api/playbooks: 파일 기반 Playbook 목록 조회
- POST /api/playbooks/{filename}/execute: 파일 기반 Playbook 실행
- GET /health: 서비스 상태
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import cast

import structlog
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from common.environment_profiles import EnvironmentProfileError
from orchestrator.execution_orchestrator import ExecutionOrchestrator
from shared.exceptions import DockerError, SimulatorException, VMError
from shared.generation_contract import BinaryProtectionConfig, WebSurfaceConfig
from shared.models import ExecuteRequest, ExecutionOptions, ExecutionResult, ExecutionStatus

logger = structlog.get_logger(__name__)

app = FastAPI(
    title="Attack Simulator - Execution Service",
    description="MITRE ATT&CK 기반 공격 시나리오 실행 서비스",
    version="0.1.0",
)

orchestrator = ExecutionOrchestrator()

_EXEC_ID_RE = re.compile(r"^[a-f0-9\-]{1,64}\Z")
_PLAYBOOK_FILE_RE = re.compile(r"^[A-Za-z0-9._-]{1,200}\.ya?ml\Z")
_SSE_MAX_ITERATIONS = 600  # SSE 스트리밍 최대 반복 (1초 간격 → 10분)
_SSE_HEARTBEAT_SECONDS = 15  # 유휴 SSE 연결 유지용 heartbeat 간격(초)


def _validate_exec_id(exec_id: str) -> None:
    """exec_id 형식을 검증한다."""
    if not _EXEC_ID_RE.match(exec_id):
        raise HTTPException(status_code=400, detail="잘못된 exec_id 형식")


def _playbook_dir() -> Path:
    """파일 기반 Playbook 디렉토리를 반환한다."""
    return Path(__file__).resolve().parents[2] / "data" / "playbooks"


def _resolve_playbook_path(filename: str) -> Path:
    """파일명으로 Playbook 경로를 안전하게 해석한다."""
    if not _PLAYBOOK_FILE_RE.match(filename):
        raise HTTPException(status_code=400, detail="잘못된 playbook 파일명 형식")

    base_dir = _playbook_dir()
    playbook_path = base_dir / filename
    if not playbook_path.exists() or not playbook_path.is_file():
        raise HTTPException(status_code=404, detail=f"Playbook 파일을 찾을 수 없음: {filename}")
    return playbook_path


async def _build_file_execute_request(
    filename: str,
    file_request: FileExecuteRequest | None,
) -> ExecuteRequest:
    """파일 기반 Playbook을 ExecuteRequest로 변환한다."""
    playbook_path = _resolve_playbook_path(filename)
    options = file_request.options if file_request is not None else ExecutionOptions()
    variables = file_request.variables if file_request is not None else {}

    loop = asyncio.get_running_loop()
    playbook = await loop.run_in_executor(
        None,
        orchestrator.load_playbook_from_yaml,
        str(playbook_path),
    )
    return ExecuteRequest(
        playbook=playbook,
        options=options,
        variables=variables,
    )


class FileExecuteRequest(BaseModel):
    """파일 기반 Playbook 실행 옵션."""

    options: ExecutionOptions = Field(default_factory=ExecutionOptions)
    variables: dict[str, str] = Field(default_factory=dict)


class AsyncExecuteAccepted(BaseModel):
    """비동기 실행 시작 응답."""

    exec_id: str
    scenario: str
    status: ExecutionStatus


class EnvironmentSetupRequest(BaseModel):
    """환경 setup 시 profile 선택 옵션."""

    profile: str | None = Field(
        default=None,
        description="환경 프로파일 이름 (예: docker_vulnerable, docker_defended)",
    )
    target_id: str | None = Field(
        default=None,
        description="실행 대상 ID (예: bof_privesc_demo, juice_shop_admin)",
    )
    web_surface: WebSurfaceConfig = Field(default_factory=WebSurfaceConfig)
    binary_protections: BinaryProtectionConfig = Field(default_factory=BinaryProtectionConfig)


async def _preflight_error_response(request: ExecuteRequest) -> JSONResponse | None:
    """실행 사전 점검 실패 시 표준화된 JSONResponse를 생성한다."""
    loop = asyncio.get_running_loop()
    issues = await loop.run_in_executor(None, orchestrator.preflight_check, request)
    if not issues:
        return None

    has_validation_issue = any(
        issue.get("code") == "UNRESOLVED_TEMPLATE_VARIABLES" for issue in issues
    )
    if has_validation_issue:
        status_code = 422
        detail = "요청 유효성 검사 실패"
    else:
        status_code = 503
        detail = "실행 환경 사전 점검 실패"

    return JSONResponse(
        status_code=status_code,
        content={
            "detail": detail,
            "errors": issues,
        },
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Pydantic/FastAPI 유효성 에러를 필드 단위로 구조화한다."""
    _ = request  # 인터페이스 호환용
    errors = []
    for err in exc.errors():
        raw_loc = [str(x) for x in err.get("loc", [])]
        # body 루트는 생략하여 클라이언트가 필드를 바로 식별하게 한다.
        loc = [token for token in raw_loc if token != "body"]
        field = ".".join(loc) if loc else "request"
        errors.append(
            {
                "field": field,
                "message": err.get("msg", ""),
                "type": err.get("type", ""),
            }
        )

    return JSONResponse(
        status_code=422,
        content={
            "detail": "요청 유효성 검사 실패",
            "errors": errors,
        },
    )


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
async def execute(request: ExecuteRequest) -> ExecutionResult | JSONResponse:
    """Playbook을 실행한다."""
    logger.info("execute_request", scenario=request.playbook.scenario)
    try:
        preflight_error = await _preflight_error_response(request)
        if preflight_error is not None:
            return preflight_error

        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(None, orchestrator.execute, request)
        return result
    except DockerError as e:
        logger.error("docker_error", error=str(e))
        raise HTTPException(status_code=503, detail="Docker 환경 오류가 발생했습니다.") from e
    except SimulatorException as e:
        logger.error("simulator_error", error=str(e))
        raise HTTPException(status_code=500, detail="실행 중 내부 오류가 발생했습니다.") from e
    except Exception as e:
        logger.error("unexpected_error", error=str(e), error_type=type(e).__name__)
        raise HTTPException(
            status_code=500,
            detail="예상치 못한 내부 오류가 발생했습니다.",
        ) from e


@app.post("/api/execute/async", response_model=AsyncExecuteAccepted, status_code=202)
async def execute_async(request: ExecuteRequest) -> AsyncExecuteAccepted | JSONResponse:
    """Playbook을 백그라운드에서 시작하고 exec_id를 즉시 반환한다."""
    logger.info("execute_async_request", scenario=request.playbook.scenario)
    try:
        preflight_error = await _preflight_error_response(request)
        if preflight_error is not None:
            return preflight_error

        loop = asyncio.get_running_loop()
        running_result = await loop.run_in_executor(None, orchestrator.start_execution, request)
        return AsyncExecuteAccepted(
            exec_id=running_result.exec_id,
            scenario=running_result.scenario,
            status=running_result.status,
        )
    except DockerError as e:
        logger.error("docker_error_async", error=str(e))
        raise HTTPException(status_code=503, detail="Docker 환경 오류가 발생했습니다.") from e
    except SimulatorException as e:
        logger.error("simulator_error_async", error=str(e))
        raise HTTPException(status_code=500, detail="실행 중 내부 오류가 발생했습니다.") from e
    except Exception as e:
        logger.error("unexpected_async_error", error=str(e), error_type=type(e).__name__)
        raise HTTPException(
            status_code=500,
            detail="예상치 못한 내부 오류가 발생했습니다.",
        ) from e


@app.get("/api/executions")
async def list_executions(
    status: str | None = Query(
        default=None,
        description=(
            "상태 필터 "
            "(pending, queued, running, success, completed, failed, blocked, timeout, cancelled)"
        ),
    ),
    offset: int = Query(default=0, ge=0, description="페이지 오프셋"),
    limit: int = Query(default=50, ge=1, le=200, description="페이지 크기"),
) -> dict:
    """실행 이력 목록을 조회한다 (페이지네이션 + 상태 필터)."""
    # 메모리 조회(list copy) 작업이라 이벤트 루프에서 직접 처리한다.
    results = orchestrator.list_executions()

    status_filter = None
    if status is not None:
        status_value = status.strip().lower()
        try:
            status_filter = ExecutionStatus(status_value)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"지원하지 않는 status: {status}") from e

    filtered = [r for r in results if status_filter is None or r.status == status_filter]
    filtered.sort(key=lambda r: r.started_at, reverse=True)

    total = len(filtered)
    page = filtered[offset : offset + limit]

    return {
        "items": [
            {
                "exec_id": r.exec_id,
                "scenario": r.scenario,
                "status": r.status.value,
                "started_at": r.started_at.isoformat(),
                "finished_at": r.finished_at.isoformat() if r.finished_at else None,
                "total_duration_seconds": r.total_duration_seconds,
                "step_count": len(r.steps),
            }
            for r in page
        ],
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": (offset + limit) < total,
    }


@app.get("/api/status/{exec_id}", response_model=ExecutionResult)
async def get_status(exec_id: str) -> ExecutionResult:
    """실행 상태를 조회한다."""
    _validate_exec_id(exec_id)
    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(None, orchestrator.get_execution, exec_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"실행 ID를 찾을 수 없음: {exec_id}")
    return cast(ExecutionResult, result)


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
        return await loop.run_in_executor(None, orchestrator.get_environment_summary)
    except Exception as e:
        logger.warning("environment_status_check_failed", error=str(e))
        return {"environments": []}


@app.post("/api/environments/setup")
async def setup_environment(request: EnvironmentSetupRequest | None = None) -> dict:
    """Docker/VM 실행 환경을 생성/시작한다 (오케스트레이터 경유)."""
    try:
        loop = asyncio.get_running_loop()
        profile = request.profile if request is not None else None
        target_id = request.target_id if request is not None else None
        web_surface = request.web_surface if request is not None else WebSurfaceConfig()
        binary_protections = (
            request.binary_protections if request is not None else BinaryProtectionConfig()
        )
        await loop.run_in_executor(
            None,
            orchestrator.setup_environment,
            profile,
            web_surface,
            binary_protections,
            target_id,
        )
        summary = await loop.run_in_executor(None, orchestrator.get_environment_summary)
        selected_profile = profile or "docker_vulnerable"
        selected_runtime = "vm" if str(selected_profile).startswith("vm_") else "docker"
        environments = summary.get("environments", [])
        current = next(
            (
                env
                for env in environments
                if env.get("type") == selected_runtime
                or (selected_runtime == "docker" and env.get("type") in (None, ""))
            ),
            environments[0] if environments else {},
        )
        return {
            "status": "started",
            "message": f"{selected_runtime.upper()} 환경이 시작되었습니다.",
            "profile": current.get("profile"),
            "target_id": current.get("target_id"),
            "target": current.get("target"),
            "web_surface": current.get("web_surface"),
            "binary_protections": current.get("binary_protections"),
            "facts": current.get("facts"),
        }
    except DockerError as e:
        logger.error("docker_setup_error", error=str(e))
        raise HTTPException(
            status_code=503, detail="Docker 환경 시작 중 오류가 발생했습니다."
        ) from e
    except EnvironmentProfileError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except VMError as e:
        logger.error("vm_setup_error", error=str(e))
        raise HTTPException(status_code=503, detail="VM 환경 시작 중 오류가 발생했습니다.") from e
    except Exception as e:
        logger.error("environment_setup_error", error=str(e))
        raise HTTPException(status_code=500, detail="환경 생성 중 내부 오류가 발생했습니다.") from e


@app.delete("/api/environments/{env_id}")
async def teardown_environment(env_id: str) -> dict:
    """환경을 삭제/정리한다 (오케스트레이터 경유)."""
    if env_id not in {"docker-default", "vm-default"}:
        raise HTTPException(status_code=404, detail=f"환경을 찾을 수 없음: {env_id}")
    try:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, orchestrator.teardown_environment, env_id)
        runtime = "VM" if env_id == "vm-default" else "Docker"
        return {"status": "stopped", "message": f"{runtime} 환경이 정리되었습니다."}
    except DockerError as e:
        # 활성 실행 메시지만 사용자에게 전달, 그 외는 일반 오류
        detail = str(e) if "활성 실행" in str(e) else "환경 정리 중 Docker 오류가 발생했습니다."
        status = 409 if "활성 실행" in str(e) else 503
        raise HTTPException(status_code=status, detail=detail) from e
    except Exception as e:
        logger.error("environment_teardown_error", error=str(e))
        raise HTTPException(status_code=500, detail="환경 정리 중 내부 오류가 발생했습니다.") from e


# ── Playbooks ──


@app.get("/api/playbooks")
async def list_playbooks() -> dict:
    """파일 기반 Playbook 목록을 조회한다."""
    base_dir = _playbook_dir()
    if not base_dir.exists():
        return {"playbooks": [], "total": 0}

    yaml_files = sorted(base_dir.glob("*.yaml")) + sorted(base_dir.glob("*.yml"))
    items = []
    loop = asyncio.get_running_loop()

    for path in yaml_files:
        try:
            playbook = await loop.run_in_executor(
                None,
                orchestrator.load_playbook_from_yaml,
                str(path),
            )
            items.append(
                {
                    "filename": path.name,
                    "scenario": playbook.scenario,
                    "step_count": len(playbook.tests),
                }
            )
        except Exception as e:
            logger.warning(
                "playbook_list_skip_invalid",
                file=str(path),
                error=str(e),
            )

    items.sort(key=lambda item: item["filename"])
    return {"playbooks": items, "total": len(items)}


@app.post("/api/playbooks/{filename}/execute", response_model=ExecutionResult)
async def execute_playbook_file(
    filename: str,
    file_request: FileExecuteRequest | None = None,
) -> ExecutionResult | JSONResponse:
    """파일 기반 Playbook을 로드하여 실행한다."""
    try:
        execute_request = await _build_file_execute_request(filename, file_request)
        preflight_error = await _preflight_error_response(execute_request)
        if preflight_error is not None:
            return preflight_error

        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(None, orchestrator.execute, execute_request)
        return result
    except ValueError as e:
        logger.error("playbook_parse_error", filename=filename, error=str(e))
        raise HTTPException(status_code=422, detail=str(e)) from e
    except DockerError as e:
        logger.error("docker_error_file_execute", filename=filename, error=str(e))
        raise HTTPException(status_code=503, detail="Docker 환경 오류가 발생했습니다.") from e
    except SimulatorException as e:
        logger.error("simulator_error_file_execute", filename=filename, error=str(e))
        raise HTTPException(status_code=500, detail="실행 중 내부 오류가 발생했습니다.") from e
    except HTTPException:
        raise
    except Exception as e:
        logger.error("unexpected_file_execute_error", filename=filename, error=str(e))
        raise HTTPException(
            status_code=500,
            detail="예상치 못한 내부 오류가 발생했습니다.",
        ) from e


@app.post(
    "/api/playbooks/{filename}/execute/async",
    response_model=AsyncExecuteAccepted,
    status_code=202,
)
async def execute_playbook_file_async(
    filename: str,
    file_request: FileExecuteRequest | None = None,
) -> AsyncExecuteAccepted | JSONResponse:
    """파일 기반 Playbook을 백그라운드에서 시작하고 exec_id를 즉시 반환한다."""
    try:
        execute_request = await _build_file_execute_request(filename, file_request)
        preflight_error = await _preflight_error_response(execute_request)
        if preflight_error is not None:
            return preflight_error

        loop = asyncio.get_running_loop()
        running_result = await loop.run_in_executor(
            None,
            orchestrator.start_execution,
            execute_request,
        )
        return AsyncExecuteAccepted(
            exec_id=running_result.exec_id,
            scenario=running_result.scenario,
            status=running_result.status,
        )
    except ValueError as e:
        logger.error("playbook_parse_async_error", filename=filename, error=str(e))
        raise HTTPException(status_code=422, detail=str(e)) from e
    except DockerError as e:
        logger.error("docker_error_file_execute_async", filename=filename, error=str(e))
        raise HTTPException(status_code=503, detail="Docker 환경 오류가 발생했습니다.") from e
    except SimulatorException as e:
        logger.error("simulator_error_file_execute_async", filename=filename, error=str(e))
        raise HTTPException(status_code=500, detail="실행 중 내부 오류가 발생했습니다.") from e
    except HTTPException:
        raise
    except Exception as e:
        logger.error("unexpected_file_execute_async_error", filename=filename, error=str(e))
        raise HTTPException(
            status_code=500,
            detail="예상치 못한 내부 오류가 발생했습니다.",
        ) from e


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
        idle_seconds = 0
        safe_id = exec_id.replace("\n", "").replace("\r", "")

        for _ in range(_SSE_MAX_ITERATIONS):  # 최대 10분 (1초 간격)
            loop = asyncio.get_running_loop()
            result = await loop.run_in_executor(None, orchestrator.get_execution, exec_id)
            emitted_event = False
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
                    emitted_event = True
                prev_step_count = len(result.steps)

            # 상태 변경 전송
            if result.status != prev_status:
                prev_status = result.status
                yield f"event: status\ndata: {result.status.value}\n\n"
                emitted_event = True

            # 실행 완료 시 종료 (RUNNING이 아닌 모든 상태)
            if result.status != ExecutionStatus.RUNNING:
                yield f"event: done\ndata: {result.status.value}\n\n"
                return

            if emitted_event:
                idle_seconds = 0
            else:
                idle_seconds += 1
                if idle_seconds >= _SSE_HEARTBEAT_SECONDS:
                    idle_seconds = 0
                    yield ": keep-alive\n\n"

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
