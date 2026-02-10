"""
LLM Generator Tests - _generate_with_llm() 메서드 테스트
"""

import pytest
from unittest.mock import Mock, patch, MagicMock
import torch

from src.generator.scenario_generator import ScenarioGenerator
from shared.exceptions import GenerationError


class TestLLMGenerator:
    """LLM 텍스트 생성 테스트"""

    def setup_method(self):
        """각 테스트 전에 실행"""
        # Mock LLM 데이터
        self.mock_tokenizer = Mock()
        self.mock_model = Mock()
        self.mock_model.device = "cpu"

        self.mock_llm = {
            'tokenizer': self.mock_tokenizer,
            'model': self.mock_model
        }

    def test_generate_with_llm_success(self):
        """LLM 텍스트 생성 성공 테스트"""
        generator = ScenarioGenerator(use_mock=True)
        generator.llm = self.mock_llm

        # Mock tokenizer 응답 (BatchEncoding처럼 .to() 메서드를 가진 객체)
        mock_inputs = Mock()
        mock_inputs.__getitem__ = Mock(return_value=torch.tensor([[1, 2, 3, 4, 5]]))
        mock_inputs_on_device = {
            'input_ids': torch.tensor([[1, 2, 3, 4, 5]])
        }
        mock_inputs.to.return_value = mock_inputs_on_device

        self.mock_tokenizer.return_value = mock_inputs
        self.mock_tokenizer.pad_token_id = 0
        self.mock_tokenizer.eos_token_id = 2

        # Mock model.generate 응답
        mock_output = torch.tensor([[1, 2, 3, 4, 5, 6, 7, 8, 9, 10]])
        self.mock_model.generate.return_value = mock_output

        # Mock tokenizer.decode 응답
        prompt = "Test prompt"
        generated_text = "Generated YAML content"
        full_response = prompt + generated_text
        self.mock_tokenizer.decode.return_value = full_response

        # 실행
        response = generator._generate_with_llm(prompt)

        # 검증
        assert response == generated_text
        self.mock_tokenizer.assert_called_once_with(prompt, return_tensors="pt")
        mock_inputs.to.assert_called_once_with("cpu")
        self.mock_model.generate.assert_called_once()

        # decode 호출 검증 (텐서 비교 문제로 인해 call_args 사용)
        decode_call = self.mock_tokenizer.decode.call_args
        assert decode_call[1]['skip_special_tokens'] is True
        assert len(decode_call[0]) == 1  # 첫 번째 인자가 있는지만 확인

    def test_generate_with_llm_no_llm_loaded(self):
        """LLM이 로드되지 않았을 때 에러 발생"""
        generator = ScenarioGenerator(use_mock=True)
        generator.llm = None

        with pytest.raises(GenerationError) as exc_info:
            generator._generate_with_llm("test prompt")

        assert "LLM not loaded" in str(exc_info.value)

    def test_generate_with_llm_uses_correct_parameters(self):
        """LLM 생성 시 올바른 파라미터 사용"""
        generator = ScenarioGenerator(use_mock=True)
        generator.llm = self.mock_llm

        # Mock 설정
        mock_inputs = Mock()
        mock_inputs_on_device = {'input_ids': torch.tensor([[1, 2, 3]])}
        mock_inputs.to.return_value = mock_inputs_on_device

        self.mock_tokenizer.return_value = mock_inputs
        self.mock_tokenizer.pad_token_id = 0
        self.mock_model.generate.return_value = torch.tensor([[1, 2, 3, 4, 5]])
        self.mock_tokenizer.decode.return_value = "prompt response"

        # 실행
        generator._generate_with_llm("test")

        # 파라미터 검증
        call_kwargs = self.mock_model.generate.call_args[1]
        assert call_kwargs['max_new_tokens'] == 1024
        assert call_kwargs['temperature'] == 0.7
        assert call_kwargs['top_p'] == 0.9
        assert call_kwargs['do_sample'] is True
        assert 'pad_token_id' in call_kwargs

    def test_generate_with_llm_uses_eos_token_if_no_pad_token(self):
        """pad_token이 없을 때 eos_token 사용"""
        generator = ScenarioGenerator(use_mock=True)
        generator.llm = self.mock_llm

        # pad_token_id가 None인 경우
        self.mock_tokenizer.pad_token_id = None
        self.mock_tokenizer.eos_token_id = 2

        mock_inputs = Mock()
        mock_inputs_on_device = {'input_ids': torch.tensor([[1, 2, 3]])}
        mock_inputs.to.return_value = mock_inputs_on_device

        self.mock_tokenizer.return_value = mock_inputs
        self.mock_model.generate.return_value = torch.tensor([[1, 2, 3, 4]])
        self.mock_tokenizer.decode.return_value = "prompt response"

        # 실행
        generator._generate_with_llm("test")

        # eos_token_id가 사용되었는지 확인
        call_kwargs = self.mock_model.generate.call_args[1]
        assert call_kwargs['pad_token_id'] == 2  # eos_token_id

    def test_generate_with_llm_handles_generation_error(self):
        """생성 중 에러 발생 시 GenerationError 발생"""
        generator = ScenarioGenerator(use_mock=True)
        generator.llm = self.mock_llm

        # Mock이 예외를 발생시키도록 설정
        self.mock_tokenizer.side_effect = RuntimeError("CUDA out of memory")

        with pytest.raises(GenerationError) as exc_info:
            generator._generate_with_llm("test prompt")

        assert "Generation failed" in str(exc_info.value)
        assert "CUDA out of memory" in str(exc_info.value)

    def test_generate_with_llm_moves_inputs_to_model_device(self):
        """입력이 모델 디바이스로 이동하는지 확인"""
        generator = ScenarioGenerator(use_mock=True)

        # Mock device
        self.mock_model.device = "cuda:0"
        generator.llm = self.mock_llm

        # Mock inputs with to() method
        mock_inputs = Mock()
        mock_inputs_on_device = {'input_ids': torch.tensor([[1, 2, 3]])}
        mock_inputs.to.return_value = mock_inputs_on_device

        self.mock_tokenizer.return_value = mock_inputs
        self.mock_tokenizer.pad_token_id = 0
        self.mock_model.generate.return_value = torch.tensor([[1, 2, 3, 4]])
        self.mock_tokenizer.decode.return_value = "prompt response"

        # 실행
        generator._generate_with_llm("test")

        # .to(device)가 호출되었는지 확인
        mock_inputs.to.assert_called_once_with("cuda:0")

    def test_generate_scenario_with_real_llm_flow(self):
        """generate_scenario가 실제 LLM 플로우를 사용하는지 테스트"""
        from shared.models import TTP
        from unittest.mock import patch

        generator = ScenarioGenerator(use_mock=False)

        # Mock 설정
        generator.llm = self.mock_llm
        generator.templates = {
            'system_prompt': 'System prompt',
            'few_shot_examples': 'Examples'
        }

        # TTPs 준비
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

        # LLM이 유효한 YAML을 반환한다고 가정
        yaml_response = """
name: Mock Generated Scenario
description: A test scenario
objective: test attack
steps:
  - stage: execution
    ttp: T1059
    description: Execute malicious code
"""

        # _generate_with_llm을 직접 mock하여 YAML 반환
        with patch.object(generator, '_generate_with_llm', return_value=yaml_response):
            # 실행 - 이제 성공해야 함
            scenario = generator.generate_scenario("test attack", ttps, num_steps=3)

        # 검증
        assert scenario.name == "Mock Generated Scenario"
        assert scenario.description == "A test scenario"
        assert scenario.objective == "test attack"
        assert len(scenario.steps) == 1
        assert scenario.steps[0].stage == "execution"
        assert scenario.steps[0].ttp_id == "T1059"
        assert scenario.steps[0].description == "Execute malicious code"
