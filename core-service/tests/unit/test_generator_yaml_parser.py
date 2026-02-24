"""
YAML Parser Tests - _parse_llm_response() 메서드 테스트
Playbook YAML 형식 (tests: [technique, command, target, expected_output])
"""

import pytest
from src.generator.scenario_generator import ScenarioGenerator
from shared.models import Scenario, AttackStep
from shared.exceptions import GenerationError


class TestYAMLParser:
    """Playbook YAML 파싱 테스트"""

    def test_parse_valid_playbook_yaml(self):
        """유효한 Playbook YAML 파싱"""
        generator = ScenarioGenerator()
        response = """
scenario: Linux Web Exploitation
tests:
  - technique: T1190
    command: "curl -s 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=id'"
    target: attacker
    expected_output: "uid="
  - technique: T1082
    command: "uname -a"
    target: victim
    expected_output: "Linux"
"""
        scenario = generator._parse_llm_response(response)

        assert scenario.scenario_name == "Linux Web Exploitation"
        assert len(scenario.steps) == 2
        assert scenario.steps[0].technique == "T1190"
        assert scenario.steps[0].parameters['command'] == "curl -s 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=id'"
        assert scenario.steps[0].parameters['target'] == "attacker"
        assert scenario.steps[0].parameters['expected_output'] == "uid="
        assert scenario.steps[1].technique == "T1082"
        assert scenario.steps[1].parameters['target'] == "victim"

    def test_parse_playbook_yaml_with_markdown_block(self):
        """마크다운 코드 블록 내 Playbook YAML 파싱"""
        generator = ScenarioGenerator()
        response = '''
Here is the playbook:

```yaml
scenario: Markdown Playbook
tests:
  - technique: T1059.004
    command: "bash -c 'id'"
    target: victim
    expected_output: "uid="
```
'''
        scenario = generator._parse_llm_response(response)

        assert scenario.scenario_name == "Markdown Playbook"
        assert len(scenario.steps) == 1
        assert scenario.steps[0].technique == "T1059.004"

    def test_parse_playbook_without_expected_output(self):
        """expected_output 없이도 파싱 가능"""
        generator = ScenarioGenerator()
        response = """
scenario: Minimal Playbook
tests:
  - technique: T1046
    command: "nmap -sT -p 22,80 {{VICTIM_IP}}"
    target: attacker
"""
        scenario = generator._parse_llm_response(response)

        assert len(scenario.steps) == 1
        assert scenario.steps[0].parameters['expected_output'] is None

    def test_parse_playbook_default_scenario_name(self):
        """scenario 필드 없으면 기본값 사용"""
        generator = ScenarioGenerator()
        response = """
tests:
  - technique: T1082
    command: "uname -a"
    target: victim
"""
        scenario = generator._parse_llm_response(response)

        assert scenario.scenario_name == "Generated Scenario"

    def test_parse_playbook_with_invalid_test_entry(self):
        """잘못된 test 항목은 건너뜀"""
        generator = ScenarioGenerator()
        response = """
scenario: Mixed Playbook
tests:
  - technique: T1190
    command: "curl http://{{VICTIM_IP}}"
    target: attacker
  - invalid_string_entry
  - technique: T1082
    command: "uname -a"
    target: victim
"""
        scenario = generator._parse_llm_response(response)

        assert len(scenario.steps) == 2
        assert scenario.steps[0].technique == "T1190"
        assert scenario.steps[1].technique == "T1082"

    def test_parse_empty_tests_raises_error(self):
        """빈 tests 배열은 에러"""
        generator = ScenarioGenerator()
        response = """
scenario: No Tests
tests: []
"""
        with pytest.raises(GenerationError) as exc_info:
            generator._parse_llm_response(response)
        assert "No steps found" in str(exc_info.value)

    def test_parse_missing_tests_raises_error(self):
        """tests 필드 자체가 없으면 에러"""
        generator = ScenarioGenerator()
        response = """
scenario: No Tests Field
description: Missing tests
"""
        with pytest.raises(GenerationError) as exc_info:
            generator._parse_llm_response(response)
        assert "No steps found" in str(exc_info.value)

    def test_parse_invalid_yaml_raises_error(self):
        """잘못된 YAML은 에러"""
        generator = ScenarioGenerator()
        response = """
scenario: Bad YAML
tests:
  - technique: "unclosed quote
"""
        with pytest.raises(GenerationError) as exc_info:
            generator._parse_llm_response(response)
        assert "Invalid YAML" in str(exc_info.value)

    def test_parse_non_dict_yaml_raises_error(self):
        """Dict가 아닌 YAML은 에러"""
        generator = ScenarioGenerator()
        response = "- item1\n- item2"

        with pytest.raises(GenerationError) as exc_info:
            generator._parse_llm_response(response)
        assert "Invalid structure" in str(exc_info.value)
