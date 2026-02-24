"""
Tests for ScenarioGenerator template loading functionality
"""

import pytest
from pathlib import Path
import tempfile
import yaml

from src.generator.scenario_generator import ScenarioGenerator
from shared.exceptions import GenerationError


class TestTemplateLoading:
    """템플릿 로딩 기능 테스트"""

    def test_load_templates_success(self):
        """기본 템플릿이 정상적으로 로드되는지 테스트"""
        generator = ScenarioGenerator()

        # 템플릿 경로 확인
        template_dir = Path(__file__).parent.parent.parent / "src" / "generator" / "templates"
        assert template_dir.exists(), f"Template directory not found: {template_dir}"

        # 템플릿 로드
        templates = generator._load_templates()

        # 반환값 구조 확인
        assert isinstance(templates, dict)
        assert 'system_prompt' in templates
        assert 'few_shot_examples' in templates

        # 내용 확인
        assert len(templates['system_prompt']) > 0
        assert len(templates['few_shot_examples']) > 0

        # 시스템 프롬프트 키워드 확인
        assert 'MITRE ATT&CK' in templates['system_prompt']
        assert 'YAML' in templates['system_prompt']

        # Few-shot 예제 확인 (example_1, example_2 등이 포함되어야 함)
        assert 'example_' in templates['few_shot_examples']

    def test_load_templates_missing_system_prompt(self):
        """system_prompt.txt가 없을 때 에러 발생"""
        generator = ScenarioGenerator()

        with tempfile.TemporaryDirectory() as tmpdir:
            # few_shot_examples.yaml만 생성 (system_prompt.txt 없음)
            examples_path = Path(tmpdir) / "few_shot_examples.yaml"
            examples_path.write_text("example_1: test")

            with pytest.raises(GenerationError) as exc_info:
                generator._load_templates(template_dir=tmpdir)

            assert "not found" in str(exc_info.value).lower()
            assert "system_prompt.txt" in str(exc_info.value)

    def test_load_templates_missing_examples(self):
        """few_shot_examples.yaml이 없을 때 에러 발생"""
        generator = ScenarioGenerator()

        with tempfile.TemporaryDirectory() as tmpdir:
            # system_prompt.txt만 생성 (few_shot_examples.yaml 없음)
            prompt_path = Path(tmpdir) / "system_prompt.txt"
            prompt_path.write_text("Test prompt")

            with pytest.raises(GenerationError) as exc_info:
                generator._load_templates(template_dir=tmpdir)

            assert "not found" in str(exc_info.value).lower()
            assert "few_shot_examples.yaml" in str(exc_info.value)

    def test_load_templates_invalid_yaml(self):
        """잘못된 YAML 형식일 때 에러 발생"""
        generator = ScenarioGenerator()

        with tempfile.TemporaryDirectory() as tmpdir:
            # system_prompt.txt 생성
            prompt_path = Path(tmpdir) / "system_prompt.txt"
            prompt_path.write_text("Test prompt")

            # 잘못된 YAML 파일 생성
            examples_path = Path(tmpdir) / "few_shot_examples.yaml"
            examples_path.write_text("invalid: yaml: content: [[[")

            with pytest.raises(GenerationError) as exc_info:
                generator._load_templates(template_dir=tmpdir)

            assert "yaml" in str(exc_info.value).lower()

    def test_load_templates_custom_directory(self):
        """커스텀 템플릿 디렉토리를 사용할 수 있는지 테스트"""
        generator = ScenarioGenerator()

        with tempfile.TemporaryDirectory() as tmpdir:
            # 커스텀 템플릿 생성
            prompt_path = Path(tmpdir) / "system_prompt.txt"
            prompt_path.write_text("Custom system prompt")

            examples_path = Path(tmpdir) / "few_shot_examples.yaml"
            examples_data = {
                'custom_example': 'name: Test\ndescription: Custom'
            }
            examples_path.write_text(yaml.dump(examples_data))

            # 커스텀 디렉토리로 로드
            templates = generator._load_templates(template_dir=tmpdir)

            assert templates['system_prompt'] == "Custom system prompt"
            assert 'custom_example' in templates['few_shot_examples']

    def test_templates_loaded_on_init_with_model(self):
        """존재하지 않는 모델명으로 초기화 시 에러 발생"""
        with pytest.raises(GenerationError):
            ScenarioGenerator(model_name="nonexistent-fake-model-xyz")

    def test_templates_not_loaded_without_model(self):
        """model_name 없이 초기화하면 templates가 None"""
        generator = ScenarioGenerator()

        assert generator.templates is None
        assert generator.llm is None

    def test_template_file_encoding(self):
        """템플릿 파일이 UTF-8로 읽혀지는지 테스트"""
        generator = ScenarioGenerator()

        with tempfile.TemporaryDirectory() as tmpdir:
            # 한글이 포함된 템플릿 생성
            prompt_path = Path(tmpdir) / "system_prompt.txt"
            prompt_path.write_text("한글 테스트 프롬프트", encoding='utf-8')

            examples_path = Path(tmpdir) / "few_shot_examples.yaml"
            examples_path.write_text("test: '한글 예제'", encoding='utf-8')

            # 로드 시도
            templates = generator._load_templates(template_dir=tmpdir)

            # 한글이 정상적으로 로드되었는지 확인
            assert '한글' in templates['system_prompt']
            assert '한글' in templates['few_shot_examples']
