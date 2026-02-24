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
        generator = ScenarioGenerator()
        generator.templates = self.mock_templates

        system_p, user_p = generator._build_prompt(
            objective="ransomware attack",
            ttps=self.sample_ttps[:5],
            num_steps=3
        )

        # system prompt는 system_p에, task 내용은 user_p에
        assert system_p == self.system_prompt
        assert self.few_shot_examples in user_p
        assert "ransomware attack" in user_p
        assert "Number of steps: 3" in user_p
        assert "T1000" in user_p  # 첫 번째 TTP

    def test_build_prompt_includes_all_provided_ttps(self):
        """전달된 TTP가 모두 프롬프트에 포함되는지 테스트 (제한은 호출 측에서 수행)"""
        generator = ScenarioGenerator()
        generator.templates = self.mock_templates

        _, user_p = generator._build_prompt(
            objective="test",
            ttps=self.sample_ttps,  # 25개
            num_steps=5
        )

        # 전달된 TTP는 모두 포함됨 (제한은 run_generator.py 호출 측에서 수행)
        assert "T1000" in user_p  # 첫 번째
        assert "T1019" in user_p  # 20번째
        assert "T1024" in user_p  # 25번째도 포함됨

    def test_build_prompt_with_empty_ttps(self):
        """TTP가 비어있을 때도 프롬프트 생성 가능"""
        generator = ScenarioGenerator()
        generator.templates = self.mock_templates

        _, user_p = generator._build_prompt(
            objective="test",
            ttps=[],
            num_steps=3
        )

        # 프롬프트는 생성되어야 하지만 TTP 리스트는 비어있음
        assert "Objective: test" in user_p
        assert "Available TTPs:" in user_p

    def test_build_prompt_without_templates_raises_error(self):
        """템플릿이 로드되지 않았을 때 에러 발생"""
        generator = ScenarioGenerator()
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
        generator = ScenarioGenerator()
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

        _, user_p = generator._build_prompt(
            objective="execute commands",
            ttps=ttps,
            num_steps=1
        )

        # TTP 정보가 올바른 형식으로 포함되어야 함
        assert "T1059.001" in user_p
        assert "PowerShell" in user_p
        assert "execution" in user_p

    def test_build_prompt_with_multiple_tactics(self):
        """여러 tactics를 가진 TTP가 올바르게 포맷되는지 테스트"""
        generator = ScenarioGenerator()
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

        _, user_p = generator._build_prompt(
            objective="persistence",
            ttps=ttps,
            num_steps=1
        )

        # 모든 tactics가 포함되어야 함
        assert "T1053" in user_p
        assert "Scheduled Task" in user_p
        assert "execution" in user_p
        assert "persistence" in user_p
        assert "privilege-escalation" in user_p

    def test_build_prompt_format_structure(self):
        """프롬프트 구조가 올바른지 테스트"""
        generator = ScenarioGenerator()
        generator.templates = self.mock_templates

        _, user_p = generator._build_prompt(
            objective="test objective",
            ttps=self.sample_ttps[:3],
            num_steps=2
        )

        # 프롬프트 구조 확인
        assert "## New Task" in user_p
        assert "Objective:" in user_p
        assert "Number of steps:" in user_p
        assert "Available TTPs:" in user_p
        assert "Generate a Playbook YAML" in user_p
        assert "Output ONLY the YAML block" in user_p

    def test_build_prompt_platform_filters_ttps(self):
        """platform 지정 시 해당 플랫폼 TTP만 포함"""
        generator = ScenarioGenerator()
        generator.templates = self.mock_templates

        ttps = [
            TTP(technique_id="T1059.004", name="Unix Shell", description="d",
                tactics=["execution"], platforms=["Linux", "macOS"]),
            TTP(technique_id="T1059.001", name="PowerShell", description="d",
                tactics=["execution"], platforms=["Windows"]),
            TTP(technique_id="T1156", name="Shell Modification", description="d",
                tactics=["persistence"], platforms=["Linux", "macOS"]),
        ]

        _, user_p = generator._build_prompt(
            objective="linux attack",
            ttps=ttps,
            num_steps=3,
            platform="Linux"
        )

        # TTP 목록 부분만 추출 (format 예시 문자열과 혼동 방지)
        start = user_p.find("Available TTPs:")
        end = user_p.find("\n\n", start)
        ttp_list_section = user_p[start:end]
        assert "T1059.004" in ttp_list_section   # Linux TTP → 포함
        assert "T1156" in ttp_list_section       # Linux TTP → 포함
        assert "T1059.001" not in ttp_list_section  # Windows 전용 → 제외
        assert "Target Platform: Linux" in user_p

    def test_build_prompt_platform_included_in_prompt(self):
        """platform이 없으면 Target Platform 줄이 없어야 함"""
        generator = ScenarioGenerator()
        generator.templates = self.mock_templates

        _, user_p = generator._build_prompt(
            objective="test",
            ttps=self.sample_ttps[:3],
            num_steps=2
        )

        assert "Target Platform:" not in user_p
