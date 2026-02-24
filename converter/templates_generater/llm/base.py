"""추상 LLM 인터페이스."""
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional


class BaseLLMAdapter(ABC):
    """LLM 어댑터 기본 클래스.

    ATT&CK 메타데이터와 Atomic Red Team 데이터를 받아
    향상된 필드를 반환.
    """

    @abstractmethod
    def enhance_template(
        self,
        attack_metadata: Dict[str, Any],
        atomic_data: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """템플릿 데이터를 향상.

        Args:
            attack_metadata: ATT&CK 메타데이터
            atomic_data: 파싱된 Atomic Red Team 데이터 (없을 수 있음)

        Returns:
            향상된 필드 dict. 최소한 {"generation_mode": "..."} 포함.
        """
        pass
