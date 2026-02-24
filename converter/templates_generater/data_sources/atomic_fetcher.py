"""Atomic Red Team YAML 파일을 GitHub에서 다운로드하고 캐시."""
import os
import urllib.request
import urllib.error
import ssl
from typing import Optional

from config import ATOMIC_BASE_URL, ATOMIC_CACHE_DIR


def _ensure_cache_dir() -> None:
    os.makedirs(ATOMIC_CACHE_DIR, exist_ok=True)


def fetch_atomic_yaml(
    technique_id: str, no_cache: bool = False
) -> Optional[str]:
    """Atomic Red Team YAML 파일을 다운로드하거나 캐시에서 반환.

    Args:
        technique_id: 기법 ID (예: T1059.001)
        no_cache: True이면 캐시를 무시하고 재다운로드

    Returns:
        캐시된 파일 경로, 또는 None (해당 기법의 Atomic 테스트가 없는 경우)
    """
    _ensure_cache_dir()
    cache_path = os.path.join(ATOMIC_CACHE_DIR, f"{technique_id}.yaml")

    if not no_cache and os.path.exists(cache_path):
        return cache_path

    url = f"{ATOMIC_BASE_URL}/{technique_id}/{technique_id}.yaml"

    try:
        # SSL 컨텍스트 설정 (일부 환경에서 인증서 문제 방지)
        ctx = ssl.create_default_context()
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, context=ctx) as response:
            data = response.read()
        with open(cache_path, "wb") as f:
            f.write(data)
        return cache_path
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None  # 해당 기법의 Atomic 테스트가 없음
        raise
    except Exception as e:
        print(f"  [WARN] {technique_id} 다운로드 실패: {e}")
        return None
