"""앱 전역 설정."""
import os
from pathlib import Path

# ── 경로 ─────────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent

# ── PostgreSQL ────────────────────────────────────────────────────────────────
DB_CONFIG = {
    "host":     "localhost",
    "port":     5432,
    "dbname":   "attack_simulator",
    "user":     "simulator",
    "password": "simulator123",
}

# ── Ollama ────────────────────────────────────────────────────────────────────
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://192.168.0.23:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3.5:9b")

# ── 실행 백엔드 ───────────────────────────────────────────────────────────────
EXECUTION_BACKEND = os.getenv("EXECUTION_BACKEND", "local").strip().lower()
EXECUTION_SERVICE_URL = os.getenv(
    "EXECUTION_SERVICE_URL",
    "http://127.0.0.1:5001",
).rstrip("/")

# ── 앱 ───────────────────────────────────────────────────────────────────────
API_HOST = "0.0.0.0"
API_PORT = 8000
