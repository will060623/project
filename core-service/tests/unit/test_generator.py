"""
Scenario Generator 테스트
LLM 기반 공격 시나리오 생성 기능 검증
"""

import pytest
from pathlib import Path
import sys

# 프로젝트 루트를 Python 경로에 추가
project_root = Path(__file__).parent.parent.parent.parent
sys.path.insert(0, str(project_root))

from shared.models import TTP
from shared.exceptions import GenerationError
from src.generator.scenario_generator import ScenarioGenerator


class TestScenarioGenerator:
    """ScenarioGenerator 클래스 테스트"""

    def test_generate_scenario_with_no_ttps_raises_error(self):
        """TTP 목록이 비어있을 때 에러 발생"""
        generator = ScenarioGenerator()

        with pytest.raises(GenerationError) as exc_info:
            generator.generate_scenario(
                objective="test attack",
                ttps=[],
                num_steps=3
            )

        assert "No TTPs provided" in str(exc_info.value)

    def test_generate_scenario_with_invalid_num_steps(self):
        """잘못된 단계 수로 시나리오 생성 시 에러"""
        generator = ScenarioGenerator()
        ttps = [
            TTP(
                technique_id="T1059",
                name="Command Execution",
                tactics=["execution"],
                platforms=["Windows"],
                description="Execute commands"
            )
        ]

        with pytest.raises(GenerationError) as exc_info:
            generator.generate_scenario(
                objective="test",
                ttps=ttps,
                num_steps=0
            )

        assert "num_steps must be greater than 0" in str(exc_info.value)
