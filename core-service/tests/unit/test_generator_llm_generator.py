"""
LLM Generator Tests - _generate_with_llm() 메서드 테스트
"""

import pytest
from unittest.mock import Mock, patch

from src.generator.scenario_generator import ScenarioGenerator
from shared.exceptions import GenerationError


class TestLLMGenerator:
    """LLM 텍스트 생성 테스트 (Ollama 기반)"""

    def setup_method(self):
        """각 테스트 전에 실행"""
        # Mock Ollama 클라이언트
        self.mock_ollama_client = Mock()
        self.mock_llm = {
            'client': self.mock_ollama_client,
            'model_name': 'test-model'
        }
        self.sample_prompt = ("You are a cybersecurity expert.", "Generate a scenario for: ransomware")

    def test_generate_with_llm_success(self):
        """LLM 텍스트 생성 성공 테스트"""
        generator = ScenarioGenerator()
        generator.llm = self.mock_llm

        mock_response = {'message': {'content': 'Generated YAML content'}}
        self.mock_ollama_client.chat.return_value = mock_response

        response = generator._generate_with_llm(self.sample_prompt)

        assert response == "Generated YAML content"
        self.mock_ollama_client.chat.assert_called_once()

    def test_generate_with_llm_no_llm_loaded(self):
        """LLM이 로드되지 않았을 때 에러 발생"""
        generator = ScenarioGenerator()
        generator.llm = None

        with pytest.raises(GenerationError) as exc_info:
            generator._generate_with_llm(self.sample_prompt)

        assert "LLM not loaded" in str(exc_info.value)

    def test_generate_with_llm_uses_correct_parameters(self):
        """LLM 생성 시 올바른 파라미터 사용"""
        generator = ScenarioGenerator()
        generator.llm = self.mock_llm

        mock_response = {'message': {'content': 'response'}}
        self.mock_ollama_client.chat.return_value = mock_response

        generator._generate_with_llm(self.sample_prompt)

        call_kwargs = self.mock_ollama_client.chat.call_args[1]
        options = call_kwargs['options']
        assert options['temperature'] == 0.7
        assert options['top_p'] == 0.9
        assert options['num_predict'] == 4096

    def test_generate_with_llm_sends_system_and_user_messages(self):
        """system/user 역할로 메시지가 분리 전달되는지 테스트"""
        generator = ScenarioGenerator()
        generator.llm = self.mock_llm

        mock_response = {'message': {'content': 'response'}}
        self.mock_ollama_client.chat.return_value = mock_response

        generator._generate_with_llm(("system content", "user content"))

        call_kwargs = self.mock_ollama_client.chat.call_args[1]
        messages = call_kwargs['messages']
        assert messages[0]['role'] == 'system'
        assert messages[0]['content'] == 'system content'
        assert messages[1]['role'] == 'user'
        assert messages[1]['content'] == 'user content'

    def test_generate_with_llm_handles_generation_error(self):
        """생성 중 에러 발생 시 GenerationError 발생"""
        generator = ScenarioGenerator()
        generator.llm = self.mock_llm

        self.mock_ollama_client.chat.side_effect = RuntimeError("Connection refused")

        with pytest.raises(GenerationError) as exc_info:
            generator._generate_with_llm(self.sample_prompt)

        assert "Generation failed" in str(exc_info.value)
        assert "Connection refused" in str(exc_info.value)

    def test_generate_scenario_with_real_llm_flow(self):
        """generate_scenario가 실제 LLM 플로우를 사용하는지 테스트"""
        from shared.models import TTP

        generator = ScenarioGenerator()
        generator.llm = self.mock_llm
        generator.templates = {
            'system_prompt': 'System prompt',
            'few_shot_examples': 'Examples'
        }

        ttps = [
            TTP(
                technique_id="T1059",
                name="Command Execution",
                description="Execute commands",
                tactics=["execution"],
                platforms=["windows"],
                data_sources=["process"]
            )
        ]

        # technique 필드 사용 (validate_scenario의 ID 검증 통과를 위해)
        yaml_response = """
scenario_name: Mock Generated Scenario
description: A test scenario
steps:
  - technique: "T1059 - Command Execution"
    description: Execute malicious code
    parameters: {}
"""

        with patch.object(generator, '_generate_with_llm', return_value=yaml_response):
            scenario = generator.generate_scenario("test attack", ttps, num_steps=3)

        assert scenario.scenario_name == "Mock Generated Scenario"
        assert scenario.description == "A test scenario"
        assert len(scenario.steps) == 1
        assert "T1059" in scenario.steps[0].technique
        assert scenario.steps[0].description == "Execute malicious code"
