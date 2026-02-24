"""상수, 경로, 대상 기법 목록 설정."""
import os
import sys

# 프로젝트 루트
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

# DSL 변환기 경로 (TechniqueLookup 재사용)
DSL_CONVERTER_DIR = os.path.join(
    os.path.dirname(PROJECT_ROOT), "DSL_변환기_데모"
)

# Atomic Red Team GitHub raw URL
ATOMIC_BASE_URL = (
    "https://raw.githubusercontent.com/redcanaryco/atomic-red-team"
    "/master/atomics"
)

# 캐시 디렉토리
ATOMIC_CACHE_DIR = os.path.join(PROJECT_ROOT, "atomic_cache")

# SQLite DB 경로
DB_PATH = os.path.join(PROJECT_ROOT, "templates.db")

# 템플릿 스키마 버전
SCHEMA_VERSION = "1.0"


def _load_all_technique_ids():
    """룩업 JSON에서 전체 기법 ID를 동적으로 로드."""
    dsl_data_dir = os.path.join(DSL_CONVERTER_DIR, "data")
    if dsl_data_dir not in sys.path:
        sys.path.insert(0, dsl_data_dir)
    # data 모듈의 상위 디렉토리도 필요
    if DSL_CONVERTER_DIR not in sys.path:
        sys.path.insert(0, DSL_CONVERTER_DIR)

    from data import TechniqueLookup
    lookup = TechniqueLookup()  # enterprise + ics + mobile 전체 로드
    return lookup.all_ids()


# 전체 기법 ID 동적 로드 (enterprise + ics + mobile)
TARGET_TECHNIQUES = _load_all_technique_ids()
