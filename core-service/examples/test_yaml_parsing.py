#!/usr/bin/env python3
"""
YAML 파싱 테스트 스크립트
JSON과 YAML 형식 모두 파싱 가능한지 확인
"""

import sys
from pathlib import Path

# 프로젝트 경로 추가
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root / "core-service" / "src"))
sys.path.insert(0, str(project_root / "shared"))

from generator.scenario_generator import ScenarioGenerator

def test_json_parsing():
    """JSON 형식 파싱 테스트"""
    print("\n[Test 1] JSON format parsing...")

    generator = ScenarioGenerator(use_mock=True)

    json_response = """
{
  "scenario_name": "테스트 시나리오",
  "description": "JSON 형식 테스트",
  "steps": [
    {
      "description": "피싱 메일을 발송합니다.",
      "technique": "T1566.001 - Phishing: Spearphishing Attachment",
      "parameters": {
        "filename": "invoice.pdf",
        "target": "finance team"
      }
    },
    {
      "description": "PowerShell을 실행합니다.",
      "technique": "T1059.001 - PowerShell",
      "parameters": {
        "command": "powershell.exe -ExecutionPolicy Bypass"
      }
    }
  ]
}
"""

    scenario = generator._parse_llm_response(json_response)

    assert scenario.scenario_name == "테스트 시나리오"
    assert len(scenario.steps) == 2
    assert scenario.steps[0].parameters["filename"] == "invoice.pdf"

    print("✓ JSON parsing successful!")
    print(f"  - Scenario: {scenario.scenario_name}")
    print(f"  - Steps: {len(scenario.steps)}")
    print(f"  - Parameters: {scenario.steps[0].parameters}")


def test_yaml_parsing():
    """YAML 형식 파싱 테스트"""
    print("\n[Test 2] YAML format parsing...")

    generator = ScenarioGenerator(use_mock=True)

    yaml_response = """
scenario_name: YAML 테스트 시나리오
description: YAML 형식으로 작성된 시나리오
steps:
  - description: SSH 브루트포스 공격을 시도합니다.
    technique: "T1110.001 - Brute Force: Password Guessing"
    parameters:
      target: 192.168.1.100
      port: 22
      wordlist: rockyou.txt

  - description: 시스템 정보를 수집합니다.
    technique: "T1082 - System Information Discovery"
    parameters:
      command: uname -a
"""

    scenario = generator._parse_llm_response(yaml_response)

    assert scenario.scenario_name == "YAML 테스트 시나리오"
    assert len(scenario.steps) == 2
    assert scenario.steps[0].parameters["target"] == "192.168.1.100"

    print("✓ YAML parsing successful!")
    print(f"  - Scenario: {scenario.scenario_name}")
    print(f"  - Steps: {len(scenario.steps)}")
    print(f"  - Parameters: {scenario.steps[0].parameters}")


def test_markdown_wrapped_json():
    """마크다운 블록으로 감싸진 JSON 파싱"""
    print("\n[Test 3] Markdown-wrapped JSON parsing...")

    generator = ScenarioGenerator(use_mock=True)

    response = """
Here is the scenario:

```json
{
  "scenario_name": "마크다운 JSON",
  "description": "코드 블록에 감싸진 JSON",
  "steps": [
    {
      "description": "테스트 단계",
      "technique": "T1059 - Command Execution",
      "parameters": {
        "test": "value"
      }
    }
  ]
}
```

Hope this helps!
"""

    scenario = generator._parse_llm_response(response)

    assert scenario.scenario_name == "마크다운 JSON"
    assert len(scenario.steps) == 1

    print("✓ Markdown-wrapped JSON parsing successful!")
    print(f"  - Scenario: {scenario.scenario_name}")


def test_markdown_wrapped_yaml():
    """마크다운 블록으로 감싸진 YAML 파싱"""
    print("\n[Test 4] Markdown-wrapped YAML parsing...")

    generator = ScenarioGenerator(use_mock=True)

    response = """
Sure, here's the attack scenario:

```yaml
scenario_name: 마크다운 YAML
description: 코드 블록에 감싸진 YAML
steps:
  - description: 웹 서버 스캔
    technique: "T1046 - Network Service Discovery"
    parameters:
      tool: nmap
      target: example.com
```

Let me know if you need anything else!
"""

    scenario = generator._parse_llm_response(response)

    assert scenario.scenario_name == "마크다운 YAML"
    assert len(scenario.steps) == 1
    assert scenario.steps[0].parameters["tool"] == "nmap"

    print("✓ Markdown-wrapped YAML parsing successful!")
    print(f"  - Scenario: {scenario.scenario_name}")


if __name__ == "__main__":
    print("\n" + "="*60)
    print("YAML/JSON Parsing Test")
    print("="*60)

    try:
        test_json_parsing()
        test_yaml_parsing()
        test_markdown_wrapped_json()
        test_markdown_wrapped_yaml()

        print("\n" + "="*60)
        print("✓ All tests passed!")
        print("="*60)
        print("\nConclusion:")
        print("  - YAML parsing: ✓ Working")
        print("  - JSON parsing: ✓ Working (backward compatible)")
        print("  - Markdown blocks: ✓ Supported")

    except AssertionError as e:
        print(f"\n✗ Test failed: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"\n✗ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
