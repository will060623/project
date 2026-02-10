"""
YAML Parser Tests - _parse_llm_response() 메서드 테스트
"""

import pytest
from src.generator.scenario_generator import ScenarioGenerator
from shared.models import Scenario, AttackStep
from shared.exceptions import GenerationError


class TestYAMLParser:
    """YAML 파싱 테스트"""

    def test_parse_valid_yaml(self):
        """유효한 YAML 파싱 테스트"""
        generator = ScenarioGenerator(use_mock=True)

        response = """
name: Test Scenario
description: A test scenario
objective: Test objective
steps:
  - stage: initial-access
    ttp: T1566.001
    description: Phishing email
  - stage: execution
    ttp: T1059.001
    description: PowerShell execution
"""

        scenario = generator._parse_llm_response(response)

        assert scenario.name == "Test Scenario"
        assert scenario.description == "A test scenario"
        assert scenario.objective == "Test objective"
        assert len(scenario.steps) == 2
        assert scenario.steps[0].stage == "initial-access"
        assert scenario.steps[0].ttp_id == "T1566.001"
        assert scenario.steps[1].stage == "execution"

    def test_parse_yaml_with_markdown_block(self):
        """마크다운 코드 블록 내 YAML 파싱"""
        generator = ScenarioGenerator(use_mock=True)

        response = """
Here is the scenario:

```yaml
name: Markdown Scenario
description: Test
objective: Test
steps:
  - stage: execution
    ttp: T1059
    description: Command execution
```

Hope this helps!
"""

        scenario = generator._parse_llm_response(response)

        assert scenario.name == "Markdown Scenario"
        assert len(scenario.steps) == 1

    def test_parse_yaml_with_generic_code_block(self):
        """언어 지정 없는 코드 블록 파싱"""
        generator = ScenarioGenerator(use_mock=True)

        response = """
```
name: Generic Block
description: Test
objective: Test
steps:
  - stage: execution
    ttp: T1059
    description: Test
```
"""

        scenario = generator._parse_llm_response(response)

        assert scenario.name == "Generic Block"

    def test_parse_yaml_with_missing_fields(self):
        """필드가 누락된 YAML (기본값 사용)"""
        generator = ScenarioGenerator(use_mock=True)

        response = """
steps:
  - stage: execution
    ttp: T1059
    description: Test step
"""

        scenario = generator._parse_llm_response(response)

        # 기본값 확인
        assert scenario.name == "Generated Scenario"
        assert scenario.description == "LLM-generated attack scenario"
        assert scenario.objective == ""
        assert len(scenario.steps) == 1

    def test_parse_yaml_with_invalid_step(self):
        """잘못된 step이 있어도 유효한 step만 파싱"""
        generator = ScenarioGenerator(use_mock=True)

        response = """
steps:
  - stage: execution
    ttp: T1059
    description: Valid step
  - invalid_step_format
  - stage: persistence
    ttp: T1053
    description: Another valid step
"""

        scenario = generator._parse_llm_response(response)

        # 유효한 step만 파싱됨
        assert len(scenario.steps) == 2
        assert scenario.steps[0].ttp_id == "T1059"
        assert scenario.steps[1].ttp_id == "T1053"

    def test_parse_invalid_yaml_raises_error(self):
        """잘못된 YAML은 에러 발생"""
        generator = ScenarioGenerator(use_mock=True)

        response = """
name: Test
steps:
  - stage: test
    ttp: T1059
    description: "unclosed quote
"""

        with pytest.raises(GenerationError) as exc_info:
            generator._parse_llm_response(response)

        assert "Invalid YAML" in str(exc_info.value)

    def test_parse_non_dict_yaml_raises_error(self):
        """Dict가 아닌 YAML은 에러 발생"""
        generator = ScenarioGenerator(use_mock=True)

        response = "- item1\n- item2\n- item3"  # List, not dict

        with pytest.raises(GenerationError) as exc_info:
            generator._parse_llm_response(response)

        assert "Invalid YAML structure" in str(exc_info.value)

    def test_parse_yaml_with_no_steps_raises_error(self):
        """Steps가 없으면 에러 발생"""
        generator = ScenarioGenerator(use_mock=True)

        response = """
name: No Steps Scenario
description: Test
objective: Test
"""

        with pytest.raises(GenerationError) as exc_info:
            generator._parse_llm_response(response)

        assert "No steps found" in str(exc_info.value)

    def test_parse_yaml_with_empty_steps_raises_error(self):
        """빈 steps 배열은 에러 발생"""
        generator = ScenarioGenerator(use_mock=True)

        response = """
name: Empty Steps
description: Test
objective: Test
steps: []
"""

        with pytest.raises(GenerationError) as exc_info:
            generator._parse_llm_response(response)

        assert "No steps found" in str(exc_info.value)
