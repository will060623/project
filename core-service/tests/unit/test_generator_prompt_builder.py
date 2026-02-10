"""
Prompt Builder Tests - _build_prompt() 메서드 테스트
"""

import pytest
from unittest.mock import patch, mock_open
from pathlib import Path

from src.generator.scenario_generator import ScenarioGenerator
from shared.models import TTP
from shared.exceptions import GenerationError


class TestPromptBuilder:
    """프롬프트 빌더 테스트"""

    def setup_method(self):
        """각 테스트 전에 실행"""
        # Mock 템플릿 데이터
        self.system_prompt = "You are a cybersecurity expert."
        self.few_shot_examples = "# Example 1\nRansomware attack example"

        self.mock_templates = {
            'system_prompt': self.system_prompt,
            'few_shot_examples': self.few_shot_examples
        }

        # 테스트용 TTP 데이터
        self.sample_ttps = [
            TTP(
                technique_id=f"T{1000+i}",
                name=f"Test Technique {i}",
                description=f"Test description {i}",
                tactics=["initial-access", "execution"],
                platforms=["windows"],
                data_sources=["process monitoring"]
            )
            for i in range(25)  # 20개 제한 테스트를 위해 25개 생성
        ]

    def test_build_prompt_basic(self):
        """기본 프롬프트 생성 테스트"""
        generator = ScenarioGenerator(use_mock=True)
        generator.templates = self.mock_templates

        prompt = generator._build_prompt(
            objective="ransomware attack",
            ttps=self.sample_ttps[:5],
            num_steps=3
        )

        # 프롬프트에 필요한 요소가 포함되어 있는지 확인
        assert self.system_prompt in prompt
        assert self.few_shot_examples in prompt
        assert "ransomware attack" in prompt
        assert "Number of steps: 3" in prompt
        assert "T1000" in prompt  # 첫 번째 TTP

    def test_build_prompt_limits_ttps_to_20(self):
        """TTP 개수가 20개로 제한되는지 테스트"""
        generator = ScenarioGenerator(use_mock=True)
        generator.templates = self.mock_templates

        prompt = generator._build_prompt(
            objective="test",
            ttps=self.sample_ttps,  # 25개
            num_steps=5
        )

        # 처음 20개만 포함되어야 함
        assert "T1000" in prompt  # 첫 번째
        assert "T1019" in prompt  # 20번째
        assert "T1020" not in prompt  # 21번째는 없어야 함
        assert "T1024" not in prompt  # 25번째는 없어야 함

    def test_build_prompt_with_empty_ttps(self):
        """TTP가 비어있을 때도 프롬프트 생성 가능"""
        generator = ScenarioGenerator(use_mock=True)
        generator.templates = self.mock_templates

        prompt = generator._build_prompt(
            objective="test",
            ttps=[],
            num_steps=3
        )

        # 프롬프트는 생성되어야 하지만 TTP 리스트는 비어있음
        assert "Objective: test" in prompt
        assert "Available TTPs:" in prompt

    def test_build_prompt_without_templates_raises_error(self):
        """템플릿이 로드되지 않았을 때 에러 발생"""
        generator = ScenarioGenerator(use_mock=True)
        generator.templates = None

        with pytest.raises(GenerationError) as exc_info:
            generator._build_prompt(
                objective="test",
                ttps=self.sample_ttps,
                num_steps=3
            )

        assert "Templates not loaded" in str(exc_info.value)

    def test_build_prompt_includes_ttp_details(self):
        """TTP 세부 정보가 프롬프트에 포함되는지 테스트"""
        generator = ScenarioGenerator(use_mock=True)
        generator.templates = self.mock_templates

        ttps = [
            TTP(
                technique_id="T1059.001",
                name="PowerShell",
                description="Execute PowerShell commands",
                tactics=["execution"],
                platforms=["windows"],
                data_sources=["process"]
            )
        ]

        prompt = generator._build_prompt(
            objective="execute commands",
            ttps=ttps,
            num_steps=1
        )

        # TTP 정보가 올바른 형식으로 포함되어야 함
        assert "T1059.001" in prompt
        assert "PowerShell" in prompt
        assert "execution" in prompt

    def test_build_prompt_with_multiple_tactics(self):
        """여러 tactics를 가진 TTP가 올바르게 포맷되는지 테스트"""
        generator = ScenarioGenerator(use_mock=True)
        generator.templates = self.mock_templates

        ttps = [
            TTP(
                technique_id="T1053",
                name="Scheduled Task",
                description="Create scheduled task",
                tactics=["execution", "persistence", "privilege-escalation"],
                platforms=["windows"],
                data_sources=["process"]
            )
        ]

        prompt = generator._build_prompt(
            objective="persistence",
            ttps=ttps,
            num_steps=1
        )

        # 모든 tactics가 포함되어야 함
        assert "T1053" in prompt
        assert "Scheduled Task" in prompt
        assert "execution" in prompt
        assert "persistence" in prompt
        assert "privilege-escalation" in prompt

    def test_build_prompt_format_structure(self):
        """프롬프트 구조가 올바른지 테스트"""
        generator = ScenarioGenerator(use_mock=True)
        generator.templates = self.mock_templates

        prompt = generator._build_prompt(
            objective="test objective",
            ttps=self.sample_ttps[:3],
            num_steps=2
        )

        # 프롬프트 구조 확인
        assert "## New Task" in prompt
        assert "Objective:" in prompt
        assert "Number of steps:" in prompt
        assert "Available TTPs:" in prompt
        assert "Generate a YAML scenario" in prompt
        assert "Output only valid YAML" in prompt
