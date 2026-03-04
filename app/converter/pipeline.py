"""
변환 파이프라인 - 시나리오 JSON → DSL YAML → Playbook IR
원본 convert.py 로직을 API 친화적으로 래핑
"""
import sys
import tempfile
import os
from pathlib import Path

from converter.dsl.parser import JsonParser
from converter.dsl.exporter import YamlExporter
from converter.playbook.converter import PlaybookAssembler
from converter.playbook.converter.template_mapper import TemplateMapper


def scenario_json_to_dsl(scenario_json: dict) -> tuple[dict, str]:
    """
    LLM 출력 JSON → DSL 구조체(dict) + YAML 문자열 반환.
    Returns: (dsl_dict, dsl_yaml_str)
    """
    import json
    content = json.dumps(scenario_json, ensure_ascii=False)
    parser  = JsonParser()
    dsl_dict = parser.parse(content)

    exporter = YamlExporter()
    dsl_yaml = exporter.export(dsl_dict)
    return dsl_dict, dsl_yaml


def dsl_to_playbook(dsl_dict: dict, platform: str = "linux") -> dict:
    """
    DSL 구조체 → Playbook IR(dict) 반환.
    임시 파일을 통해 PlaybookAssembler에 전달.
    """
    exporter  = YamlExporter()
    mapper    = TemplateMapper()
    assembler = PlaybookAssembler(mapper)

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".yaml", delete=False, encoding="utf-8"
    ) as tmp:
        tmp.write(exporter.export(dsl_dict))
        tmp_path = tmp.name

    try:
        playbook_ir = assembler.assemble(tmp_path, platform=platform)
    finally:
        os.unlink(tmp_path)

    return playbook_ir


def run_pipeline(scenario_json: dict, platform: str = "linux") -> tuple[dict, str, dict]:
    """
    전체 파이프라인 실행.
    Returns: (dsl_dict, dsl_yaml, playbook_ir)
    """
    dsl_dict, dsl_yaml = scenario_json_to_dsl(scenario_json)
    playbook_ir        = dsl_to_playbook(dsl_dict, platform=platform)
    return dsl_dict, dsl_yaml, playbook_ir
