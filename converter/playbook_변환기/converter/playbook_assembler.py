"""DSL + 템플릿 매핑 결과를 Playbook IR(중간 표현)로 조립."""
from datetime import datetime, timezone
from typing import Dict, Any, List

from converter.dsl_loader import load_dsl
from converter.template_mapper import TemplateMapper
from config import DEFAULT_PLATFORM


class PlaybookAssembler:
    """DSL 파일을 로드하고 템플릿과 매핑하여 Playbook IR을 생성."""

    def __init__(self, mapper: TemplateMapper):
        self.mapper = mapper

    def assemble(
        self, dsl_path: str, platform: str = DEFAULT_PLATFORM
    ) -> Dict[str, Any]:
        """DSL 파일로부터 Playbook IR을 생성.

        Args:
            dsl_path: DSL 파일 경로
            platform: 타겟 플랫폼 (windows/linux)

        Returns:
            Playbook IR dict
        """
        dsl = load_dsl(dsl_path)
        metadata = dsl["metadata"]
        attack_chain = dsl["attack_chain"]

        # 각 step을 템플릿과 매핑
        steps = []
        mapped_count = 0
        for step in attack_chain:
            mapped_step = self.mapper.map_step(step, platform=platform)
            steps.append(mapped_step)
            if mapped_step.get("mapped"):
                mapped_count += 1

        total = len(steps)
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        return {
            # ── 기존 필드 ──────────────────────────────────────────────────
            "playbook_name": metadata.get("name", "Unnamed Playbook"),
            "description": metadata.get("description", ""),
            "severity": metadata.get("severity", "medium"),
            "scenario_type": metadata.get("scenario_type", "linear"),
            "target_platform": platform,
            "generated_at": now,
            "total_steps": total,
            "mapped_steps": mapped_count,
            "unmapped_steps": total - mapped_count,
            "steps": steps,
            # ── v1.1 추가 필드 ─────────────────────────────────────────────
            "dsl_version": dsl.get("dsl_version", "legacy"),
            "scenario_id": dsl.get("scenario", {}).get("id", ""),
            "assets": dsl.get("assets", {}),
        }
