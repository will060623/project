"""앱 전역 설정."""

import os
from pathlib import Path

# ── 경로 ─────────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent

# ── PostgreSQL ────────────────────────────────────────────────────────────────
DB_CONFIG = {
    "host": os.getenv("APP_DB_HOST", "localhost"),
    "port": int(os.getenv("APP_DB_PORT", "5432")),
    "dbname": os.getenv("APP_DB_NAME", "attack_simulator"),
    "user": os.getenv("APP_DB_USER", "simulator"),
    "password": os.getenv("APP_DB_PASSWORD", "simulator123"),
}

# ── Ollama ────────────────────────────────────────────────────────────────────
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://223.195.33.105:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:14b")

# ── 실행 백엔드 ───────────────────────────────────────────────────────────────
EXECUTION_BACKEND = os.getenv("EXECUTION_BACKEND", "local").strip().lower()
EXECUTION_SERVICE_URL = os.getenv(
    "EXECUTION_SERVICE_URL",
    "http://127.0.0.1:5001",
).rstrip("/")

# ── 앱 ───────────────────────────────────────────────────────────────────────
API_HOST = os.getenv("API_HOST", "0.0.0.0")
API_PORT = int(os.getenv("API_PORT", "8000"))
