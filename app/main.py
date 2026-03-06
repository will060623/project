"""
Attack Simulator Backend API
FastAPI 메인 진입점
"""

from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from routes.core import router as core_router
from routes.execution import router as execution_router
from routes.scenario import router as scenario_router

app = FastAPI(
    title="Attack Simulator API",
    description="MITRE ATT&CK 기반 LLM 사이버공격 시뮬레이션 플랫폼",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(scenario_router)
app.include_router(execution_router)
app.include_router(core_router)


def _flatten_validation_errors(exc: Exception) -> list[dict[str, str]]:
    errors = []
    if isinstance(exc, RequestValidationError | ValidationError):
        for item in exc.errors():
            loc = item.get("loc", ())
            if isinstance(loc, list | tuple):
                field = ".".join(str(p) for p in loc if p != "body") or "body"
            else:
                field = str(loc or "body")
            errors.append(
                {
                    "field": field,
                    "message": str(item.get("msg", "validation error")),
                    "type": str(item.get("type", "value_error")),
                }
            )
    return errors


@app.exception_handler(RequestValidationError)
async def handle_request_validation_error(_, exc: RequestValidationError):
    details = _flatten_validation_errors(exc)
    return JSONResponse(
        status_code=422,
        content={"error": "validation_error", "details": details},
    )


@app.exception_handler(ValidationError)
async def handle_pydantic_validation_error(_, exc: ValidationError):
    details = _flatten_validation_errors(exc)
    return JSONResponse(
        status_code=422,
        content={"error": "validation_error", "details": details},
    )


# 대시보드 정적 파일
_DASHBOARD = Path(__file__).parent / "dashboard"
if _DASHBOARD.exists():
    app.mount("/static", StaticFiles(directory=str(_DASHBOARD)), name="static")


@app.get("/")
async def root():
    index = _DASHBOARD / "index.html"
    if index.exists():
        return FileResponse(str(index))
    return {"message": "Attack Simulator API", "docs": "/docs"}


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "app-fastapi",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


if __name__ == "__main__":
    import uvicorn
    from config import API_HOST, API_PORT

    uvicorn.run("main:app", host=API_HOST, port=API_PORT, reload=True)
