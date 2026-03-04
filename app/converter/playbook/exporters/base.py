"""추상 Exporter 인터페이스."""
from abc import ABC, abstractmethod
from typing import Dict, Any


class BaseExporter(ABC):
    """Playbook IR을 특정 형식으로 내보내는 추상 클래스."""

    @abstractmethod
    def export(self, playbook_ir: Dict[str, Any]) -> str:
        """Playbook IR을 문자열로 변환."""
        pass

    def export_to_file(
        self, playbook_ir: Dict[str, Any], filepath: str
    ) -> None:
        """Playbook IR을 파일로 저장."""
        content = self.export(playbook_ir)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)
