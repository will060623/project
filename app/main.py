"""
Attack Simulator Backend API
FastAPI 메인 진입점
"""
import sys
from pathlib import Path

# 앱 루트를 sys.path에 추가 (내부 모듈 절대 임포트용)
_APP_ROOT = Path(__file__).parent
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from routes.scenario  import router as scenario_router
from routes.execution import router as execution_router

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

# 대시보드 정적 파일
_DASHBOARD = _APP_ROOT / "dashboard"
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
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn
    from config import API_HOST, API_PORT
    uvicorn.run("main:app", host=API_HOST, port=API_PORT, reload=True)
