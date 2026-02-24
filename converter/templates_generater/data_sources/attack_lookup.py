"""DSL 변환기의 TechniqueLookup을 재사용하여 ATT&CK 메타데이터를 조회."""
import sys
import os
from typing import Optional, Dict, Any

from config import DSL_CONVERTER_DIR

# DSL 변환기의 data 모듈을 import하기 위해 sys.path에 추가
if DSL_CONVERTER_DIR not in sys.path:
    sys.path.insert(0, DSL_CONVERTER_DIR)

from data import TechniqueLookup

# 싱글턴 인스턴스
_lookup: Optional[TechniqueLookup] = None


def _get_lookup() -> TechniqueLookup:
    global _lookup
    if _lookup is None:
        _lookup = TechniqueLookup(domains=["enterprise"])
    return _lookup


def get_attack_metadata(technique_id: str) -> Optional[Dict[str, Any]]:
    """ATT&CK 기법 메타데이터를 반환.

    Returns:
        {technique_id, technique_name, tactic, platforms, description} 또는 None
    """
    lookup = _get_lookup()
    entry = lookup.get(technique_id)
    if entry is None:
        return None

    return {
        "technique_id": technique_id,
        "technique_name": lookup.get_technique_name(technique_id),
        "tactic": {
            "id": lookup.get_first_tactic_id(technique_id),
            "name": lookup.get_first_tactic_name(technique_id),
        },
        "platforms": lookup.get_platforms(technique_id),
        "description": lookup.get_description(technique_id),
    }
