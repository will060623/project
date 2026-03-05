"""앱 전역 설정."""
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
OLLAMA_HOST  = "http://223.195.33.105:11434"
OLLAMA_MODEL = "qwen2.5:14b"

# ── 앱 ───────────────────────────────────────────────────────────────────────
API_HOST = "0.0.0.0"
API_PORT = 8000
