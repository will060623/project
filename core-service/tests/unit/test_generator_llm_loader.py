"""
Tests for ScenarioGenerator LLM loading functionality
"""

import pytest
from unittest.mock import Mock, patch, MagicMock

from src.generator.scenario_generator import ScenarioGenerator
from shared.exceptions import GenerationError


class TestLLMLoader:
    """LLM 로더 기능 테스트"""

    @patch('transformers.AutoTokenizer')
    @patch('transformers.AutoModelForCausalLM')
    def test_load_llm_success(self, mock_model_class, mock_tokenizer_class):
        """LLM이 정상적으로 로드되는지 테스트"""
        # Mock tokenizer
        mock_tokenizer = Mock()
        mock_tokenizer.pad_token = None
        mock_tokenizer.eos_token = "<eos>"
        mock_tokenizer_class.from_pretrained.return_value = mock_tokenizer

        # Mock model
        mock_model = Mock()
        mock_model.config.model_type = "llama"
        mock_model.device = "cuda:0"
        mock_model.dtype = "torch.float16"
        mock_model_class.from_pretrained.return_value = mock_model

        generator = ScenarioGenerator(use_mock=True)
        llm = generator._load_local_llm("test/model/path")

        # 반환값 구조 확인
        assert isinstance(llm, dict)
        assert 'model' in llm
        assert 'tokenizer' in llm
        assert llm['model'] == mock_model
        assert llm['tokenizer'] == mock_tokenizer

        # from_pretrained가 올바른 인자로 호출되었는지 확인
        mock_tokenizer_class.from_pretrained.assert_called_once_with(
            "test/model/path",
            trust_remote_code=False
        )
        mock_model_class.from_pretrained.assert_called_once()

        # 패딩 토큰이 설정되었는지 확인
        assert mock_tokenizer.pad_token == "<eos>"

    @patch('transformers.AutoTokenizer')
    @patch('transformers.AutoModelForCausalLM')
    def test_load_llm_with_existing_pad_token(self, mock_model_class, mock_tokenizer_class):
        """pad_token이 이미 있는 경우 덮어쓰지 않는지 테스트"""
        # Mock tokenizer with existing pad_token
        mock_tokenizer = Mock()
        mock_tokenizer.pad_token = "<pad>"
        mock_tokenizer.eos_token = "<eos>"
        mock_tokenizer_class.from_pretrained.return_value = mock_tokenizer

        # Mock model
        mock_model = Mock()
        mock_model.config.model_type = "mistral"
        mock_model.device = "cpu"
        mock_model.dtype = "torch.float16"
        mock_model_class.from_pretrained.return_value = mock_model

        generator = ScenarioGenerator(use_mock=True)
        llm = generator._load_local_llm("test/model")

        # 기존 pad_token이 유지되는지 확인
        assert llm['tokenizer'].pad_token == "<pad>"

    @patch('transformers.AutoTokenizer')
    @patch('transformers.AutoModelForCausalLM')
    def test_load_llm_model_not_found(self, mock_model_class, mock_tokenizer_class):
        """모델을 찾을 수 없을 때 에러 발생"""
        # OSError 발생 시뮬레이션 (모델 파일 없음)
        mock_tokenizer_class.from_pretrained.side_effect = OSError("Model not found")

        generator = ScenarioGenerator(use_mock=True)

        with pytest.raises(GenerationError) as exc_info:
            generator._load_local_llm("nonexistent/model")

        assert "not found" in str(exc_info.value).lower()

    @patch('transformers.AutoTokenizer')
    def test_load_llm_import_error(self, mock_tokenizer_class):
        """transformers 라이브러리가 없을 때 에러 발생"""
        # ImportError 발생 시뮬레이션
        mock_tokenizer_class.from_pretrained.side_effect = ImportError("No module named 'transformers'")

        generator = ScenarioGenerator(use_mock=True)

        with pytest.raises(GenerationError) as exc_info:
            generator._load_local_llm("test/model")

        assert "dependencies missing" in str(exc_info.value).lower() or "import" in str(exc_info.value).lower()

    @patch('transformers.AutoTokenizer')
    @patch('transformers.AutoModelForCausalLM')
    def test_load_llm_generic_error(self, mock_model_class, mock_tokenizer_class):
        """기타 예외 발생 시 에러 처리"""
        # Mock tokenizer는 성공
        mock_tokenizer = Mock()
        mock_tokenizer.pad_token = None
        mock_tokenizer.eos_token = "<eos>"
        mock_tokenizer_class.from_pretrained.return_value = mock_tokenizer

        # Model 로드 시 일반 예외 발생
        mock_model_class.from_pretrained.side_effect = RuntimeError("CUDA out of memory")

        generator = ScenarioGenerator(use_mock=True)

        with pytest.raises(GenerationError) as exc_info:
            generator._load_local_llm("test/model")

        assert "loading failed" in str(exc_info.value).lower()

    @patch('transformers.AutoTokenizer')
    @patch('transformers.AutoModelForCausalLM')
    def test_load_llm_torch_dtype_parameter(self, mock_model_class, mock_tokenizer_class):
        """torch dtype와 device_map이 올바르게 설정되는지 테스트"""
        # Mock setup
        mock_tokenizer = Mock()
        mock_tokenizer.pad_token = "<pad>"
        mock_tokenizer_class.from_pretrained.return_value = mock_tokenizer

        mock_model = Mock()
        mock_model.config.model_type = "llama"
        mock_model.device = "cuda"
        mock_model.dtype = "torch.float16"
        mock_model_class.from_pretrained.return_value = mock_model

        generator = ScenarioGenerator(use_mock=True)
        generator._load_local_llm("test/model")

        # from_pretrained가 올바른 파라미터로 호출되었는지 확인
        call_kwargs = mock_model_class.from_pretrained.call_args[1]
        assert call_kwargs['device_map'] == "auto"
        assert 'torch_dtype' in call_kwargs
        assert call_kwargs['low_cpu_mem_usage'] == True
        assert call_kwargs['trust_remote_code'] == False

    def test_init_with_model_path_attempts_load(self):
        """model_path가 주어지면 LLM 로드 시도"""
        with patch.object(ScenarioGenerator, '_load_local_llm') as mock_load:
            mock_load.return_value = {'model': Mock(), 'tokenizer': Mock()}

            with patch.object(ScenarioGenerator, '_load_templates') as mock_templates:
                mock_templates.return_value = {'system_prompt': 'test', 'few_shot_examples': 'test'}

                generator = ScenarioGenerator(model_path="test/model", use_mock=False)

                # _load_local_llm이 호출되었는지 확인
                mock_load.assert_called_once_with("test/model")
                mock_templates.assert_called_once()

                # llm과 templates가 설정되었는지 확인
                assert generator.llm is not None
                assert generator.templates is not None

    def test_init_with_mock_skips_load(self):
        """use_mock=True이면 LLM 로드 건너뛰기"""
        with patch.object(ScenarioGenerator, '_load_local_llm') as mock_load:
            generator = ScenarioGenerator(use_mock=True)

            # _load_local_llm이 호출되지 않았는지 확인
            mock_load.assert_not_called()

            # llm이 None인지 확인
            assert generator.llm is None
            assert generator.templates is None

    @patch('transformers.AutoTokenizer')
    @patch('transformers.AutoModelForCausalLM')
    def test_load_llm_trust_remote_code_disabled(self, mock_model_class, mock_tokenizer_class):
        """보안을 위해 trust_remote_code가 비활성화되는지 테스트"""
        # Mock setup
        mock_tokenizer = Mock()
        mock_tokenizer.pad_token = "<pad>"
        mock_tokenizer_class.from_pretrained.return_value = mock_tokenizer

        mock_model = Mock()
        mock_model.config.model_type = "llama"
        mock_model.device = "cpu"
        mock_model.dtype = "torch.float16"
        mock_model_class.from_pretrained.return_value = mock_model

        generator = ScenarioGenerator(use_mock=True)
        generator._load_local_llm("test/model")

        # trust_remote_code=False로 호출되었는지 확인 (보안)
        tokenizer_call_kwargs = mock_tokenizer_class.from_pretrained.call_args[1]
        model_call_kwargs = mock_model_class.from_pretrained.call_args[1]

        assert tokenizer_call_kwargs['trust_remote_code'] == False
        assert model_call_kwargs['trust_remote_code'] == False
