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

from shared.models import TTP, Scenario, AttackStep
from shared.exceptions import GenerationError
from src.generator.scenario_generator import ScenarioGenerator


class TestScenarioGenerator:
    """ScenarioGenerator 클래스 테스트"""

    def test_generate_simple_scenario(self):
        """간단한 시나리오 생성 테스트"""
        # Arrange
        generator = ScenarioGenerator(use_mock=True)
        objective = "ransomware attack"
        ttps = [
            TTP(
                technique_id="T1566.001",
                name="Spearphishing Attachment",
                tactics=["initial-access"],
                platforms=["Windows"],
                description="Adversaries may send spearphishing emails with malicious attachments"
            ),
            TTP(
                technique_id="T1059.001",
                name="PowerShell",
                tactics=["execution"],
                platforms=["Windows"],
                description="Adversaries may abuse PowerShell commands"
            ),
            TTP(
                technique_id="T1486",
                name="Data Encrypted for Impact",
                tactics=["impact"],
                platforms=["Windows"],
                description="Adversaries may encrypt data on target systems"
            )
        ]

        # Act
        scenario = generator.generate_scenario(
            objective=objective,
            ttps=ttps,
            num_steps=3
        )

        # Assert
        assert isinstance(scenario, Scenario)
        assert scenario.objective == objective
        assert len(scenario.steps) == 3
        assert all(isinstance(step, AttackStep) for step in scenario.steps)

    def test_validate_scenario_with_valid_kill_chain(self):
        """올바른 kill chain 순서의 시나리오 검증"""
        # Arrange
        generator = ScenarioGenerator(use_mock=True)
        scenario = Scenario(
            name="Valid Attack",
            description="Attack following kill chain",
            objective="data exfiltration",
            steps=[
                AttackStep(stage="initial-access", ttp_id="T1566", description="Phishing"),
                AttackStep(stage="execution", ttp_id="T1059", description="Command execution"),
                AttackStep(stage="persistence", ttp_id="T1053", description="Scheduled task"),
                AttackStep(stage="exfiltration", ttp_id="T1041", description="Exfiltrate data"),
            ]
        )

        # Act
        result = generator.validate_scenario(scenario)

        # Assert
        assert result is True

    def test_validate_scenario_rejects_empty_steps(self):
        """빈 단계가 있는 시나리오 거부"""
        # Arrange
        generator = ScenarioGenerator(use_mock=True)
        scenario = Scenario(
            name="Empty Attack",
            description="No steps",
            objective="test",
            steps=[]
        )

        # Act
        result = generator.validate_scenario(scenario)

        # Assert
        assert result is False

    def test_generate_scenario_with_no_ttps_raises_error(self):
        """TTP 목록이 비어있을 때 에러 발생"""
        # Arrange
        generator = ScenarioGenerator(use_mock=True)

        # Act & Assert
        with pytest.raises(GenerationError) as exc_info:
            generator.generate_scenario(
                objective="test attack",
                ttps=[],
                num_steps=3
            )

        assert "No TTPs provided" in str(exc_info.value)

    def test_generate_scenario_with_invalid_num_steps(self):
        """잘못된 단계 수로 시나리오 생성 시 에러"""
        # Arrange
        generator = ScenarioGenerator(use_mock=True)
        ttps = [
            TTP(
                technique_id="T1059",
                name="Command Execution",
                tactics=["execution"],
                platforms=["Windows"],
                description="Execute commands"
            )
        ]

        # Act & Assert
        with pytest.raises(GenerationError) as exc_info:
            generator.generate_scenario(
                objective="test",
                ttps=ttps,
                num_steps=0
            )

        assert "num_steps must be greater than 0" in str(exc_info.value)
