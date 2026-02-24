"""Playbook 변환기 상수 및 경로 설정."""
import os

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

# 템플릿 자동 생성기의 DB 경로
TEMPLATE_DB_PATH = os.path.join(
    os.path.dirname(PROJECT_ROOT), "templates_generater", "templates.db"
)

# 템플릿 자동 생성기 경로 (SQLiteStore 재사용)
TEMPLATE_GENERATOR_DIR = os.path.join(
    os.path.dirname(PROJECT_ROOT), "templates_generater"
)

# 기본 출력 디렉토리
OUTPUT_DIR = os.path.join(PROJECT_ROOT, "output")

# 기본 타겟 플랫폼
DEFAULT_PLATFORM = "windows"

# 지원하는 출력 형식
SUPPORTED_FORMATS = ["ps1", "py", "yaml", "all"]
