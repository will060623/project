"""Playbook 변환기 설정 - app 패키지용."""

from pathlib import Path

# 이 파일이 있는 디렉토리 = app/converter/playbook/
_HERE = Path(__file__).parent

# templates.db는 같은 폴더에 복사됨
TEMPLATE_DB_PATH = str(_HERE / "templates.db")

DEFAULT_PLATFORM = "linux"
SUPPORTED_FORMATS = ["ps1", "py", "yaml", "all"]
