"""LLM 없이 직접 병합하는 기본 어댑터."""
from typing import Dict, Any, Optional

from .base import BaseLLMAdapter


class DirectMerger(BaseLLMAdapter):
    """LLM 없이 ATT&CK + Atomic 데이터를 직접 병합.

    별도의 API 키 없이 동작하는 기본 모드.
    """

    def enhance_template(
        self,
        attack_metadata: Dict[str, Any],
        atomic_data: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        return {"generation_mode": "direct_merge"}
