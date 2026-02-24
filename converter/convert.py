#!/usr/bin/env python3
"""
통합 변환기 - 시나리오 파일을 한 번에 실행 가능한 Playbook으로 변환

파이프라인:
  시나리오(.txt/.json/.yaml) → DSL(YAML) → Playbook(.ps1/.py/.yaml)

사용법:
  python convert.py                                  # scenarios/ 폴더 전체 변환
  python convert.py scenario.txt                     # 단일 파일 변환
  python convert.py scenario.txt --format ps1        # PowerShell만 출력
  python convert.py --platform linux                 # 리눅스 대상
"""

import argparse
import os
import sys
import tempfile
from pathlib import Path

# 프로젝트 루트 설정
CONVERTER_ROOT = os.path.dirname(os.path.abspath(__file__))
DSL_CONVERTER_DIR = os.path.join(CONVERTER_ROOT, "DSL_변환기_데모")
PLAYBOOK_CONVERTER_DIR = os.path.join(CONVERTER_ROOT, "playbook_변환기")
SCENARIOS_DIR = os.path.join(CONVERTER_ROOT, "scenarios")
OUTPUT_DIR = os.path.join(CONVERTER_ROOT, "output")

# DSL 변환기 모듈 로드
sys.path.insert(0, DSL_CONVERTER_DIR)
from parser import TxtParser, JsonParser, YamlParser
from exporter import YamlExporter

# playbook 변환기 모듈 로드
sys.path.insert(0, PLAYBOOK_CONVERTER_DIR)
from converter.template_mapper import TemplateMapper
from converter.playbook_assembler import PlaybookAssembler
from exporters import PowerShellExporter, PythonExporter, YamlPlaybookExporter


PLAYBOOK_EXPORTERS = {
    "ps1": ("PowerShell", PowerShellExporter(), ".ps1"),
    "py": ("Python", PythonExporter(), ".py"),
    "yaml": ("YAML", YamlPlaybookExporter(), ".yaml"),
}

SUPPORTED_INPUT_EXTS = {".txt", ".md", ".json", ".yaml", ".yml"}


def detect_format(filepath: str) -> str:
    """파일 확장자로 입력 포맷 감지."""
    ext = Path(filepath).suffix.lower()
    if ext in (".txt", ".md"):
        return "txt"
    elif ext == ".json":
        return "json"
    elif ext in (".yaml", ".yml"):
        return "yaml"
    else:
        raise ValueError(f"지원하지 않는 확장자: {ext}")


def scenario_to_dsl(input_filepath: str) -> dict:
    """시나리오 파일을 파싱하여 DSL 구조체(dict)로 변환."""
    fmt = detect_format(input_filepath)

    with open(input_filepath, "r", encoding="utf-8") as f:
        content = f.read()

    if fmt == "txt":
        return TxtParser().parse(content)
    elif fmt == "json":
        return JsonParser().parse(content)
    else:
        return YamlParser().parse(content)


def dsl_to_playbook(dsl_data: dict, dsl_name: str, platform: str = "windows") -> dict:
    """DSL 구조체를 Playbook IR로 변환.

    DSL 데이터를 임시 YAML 파일로 저장한 뒤 PlaybookAssembler에 전달.
    """
    yaml_exporter = YamlExporter()
    mapper = TemplateMapper()
    assembler = PlaybookAssembler(mapper)

    # 임시 YAML 파일 생성 (PlaybookAssembler가 파일 경로를 요구)
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".yaml", delete=False, encoding="utf-8"
    ) as tmp:
        tmp.write(yaml_exporter.export(dsl_data))
        tmp_path = tmp.name

    try:
        playbook_ir = assembler.assemble(tmp_path, platform=platform)
    finally:
        os.unlink(tmp_path)

    return playbook_ir


def convert_file(
    input_filepath: str,
    output_format: str = "yaml",
    platform: str = "windows",
    output_dir: str = None,
):
    """단일 시나리오 파일을 Playbook으로 변환."""
    if output_dir is None:
        output_dir = OUTPUT_DIR

    os.makedirs(output_dir, exist_ok=True)
    filename = Path(input_filepath).stem

    print(f"\n{'='*60}")
    print(f"[1/2] DSL 변환: {Path(input_filepath).name}")
    print(f"{'='*60}")

    # Step 1: 시나리오 → DSL
    dsl_data = scenario_to_dsl(input_filepath)
    steps = dsl_data.get("attack_chain", [])
    print(f"  추출된 공격 단계: {len(steps)}개")

    if not steps:
        print(f"  [!] 공격 단계가 없습니다. 건너뜁니다.")
        return

    # 중간 DSL 파일도 output에 저장
    dsl_output_path = os.path.join(output_dir, f"{filename}_dsl.yaml")
    YamlExporter().export_to_file(dsl_data, dsl_output_path)
    print(f"  DSL 저장: {dsl_output_path}")

    print(f"\n{'='*60}")
    print(f"[2/2] Playbook 변환: {filename}")
    print(f"{'='*60}")

    # Step 2: DSL → Playbook
    playbook_ir = dsl_to_playbook(dsl_data, filename, platform=platform)
    print(f"  Playbook: {playbook_ir['playbook_name']}")
    print(
        f"  Steps: {playbook_ir['total_steps']} "
        f"(매핑: {playbook_ir['mapped_steps']}, 미매핑: {playbook_ir['unmapped_steps']})"
    )

    # 출력 형식 결정
    if output_format == "all":
        formats_to_export = ["ps1", "py", "yaml"]
    else:
        formats_to_export = [output_format]

    # yaml 형식과 나머지를 분리 (yaml은 linux platform 강제 적용)
    yaml_formats = [f for f in formats_to_export if f == "yaml"]
    other_formats = [f for f in formats_to_export if f != "yaml"]

    # ps1 / py: 사용자가 지정한 platform 그대로 사용
    if other_formats:
        for fmt_key in other_formats:
            label, exporter, ext = PLAYBOOK_EXPORTERS[fmt_key]
            output_name = f"{filename}_playbook{ext}"
            filepath = os.path.join(output_dir, output_name)
            exporter.export_to_file(playbook_ir, filepath)
            print(f"  [{label}] {filepath}")

    # yaml: linux platform으로 별도 재조립 후 출력
    if yaml_formats:
        if platform != "linux":
            print(f"  [*] YAML 출력: platform=linux 자동 적용 (Docker Ubuntu 환경)")
            yaml_ir = dsl_to_playbook(dsl_data, filename, platform="linux")
        else:
            yaml_ir = playbook_ir

        for fmt_key in yaml_formats:
            label, exporter, ext = PLAYBOOK_EXPORTERS[fmt_key]
            output_name = f"{filename}_playbook{ext}"
            filepath = os.path.join(output_dir, output_name)
            exporter.export_to_file(yaml_ir, filepath)
            print(f"  [{label}] {filepath}")

    print(f"\n  변환 완료!")


def convert_all(
    scenarios_dir: str = None,
    output_format: str = "yaml",
    platform: str = "windows",
    output_dir: str = None,
):
    """scenarios 폴더의 모든 시나리오 파일을 변환."""
    if scenarios_dir is None:
        scenarios_dir = SCENARIOS_DIR

    if not os.path.isdir(scenarios_dir):
        print(f"[ERROR] scenarios 폴더가 없습니다: {scenarios_dir}", file=sys.stderr)
        sys.exit(1)

    # 입력 파일 수집
    files = []
    for f in sorted(os.listdir(scenarios_dir)):
        if Path(f).suffix.lower() in SUPPORTED_INPUT_EXTS:
            files.append(os.path.join(scenarios_dir, f))

    if not files:
        print(f"[!] scenarios 폴더에 변환할 파일이 없습니다: {scenarios_dir}")
        return

    print(f"변환 대상: {len(files)}개 파일")
    print(f"출력 폴더: {output_dir or OUTPUT_DIR}")
    print(f"플랫폼: {platform}")
    print(f"출력 형식: {output_format}")

    success = 0
    failed = 0
    for filepath in files:
        try:
            convert_file(filepath, output_format, platform, output_dir)
            success += 1
        except Exception as e:
            print(f"\n[ERROR] {Path(filepath).name}: {e}")
            failed += 1

    print(f"\n{'='*60}")
    print(f"전체 결과: 성공 {success}개, 실패 {failed}개")
    print(f"{'='*60}")


def main():
    parser = argparse.ArgumentParser(
        description="시나리오 → Playbook 통합 변환기",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
사용 예시:
  python convert.py                                  scenarios/ 폴더 전체 변환
  python convert.py input_sample.txt                 단일 파일 변환
  python convert.py input_sample.txt --format ps1    PowerShell만 출력
  python convert.py --platform linux                 리눅스 대상
  python convert.py -o ./my_output                   출력 폴더 지정
        """,
    )

    parser.add_argument(
        "input",
        nargs="?",
        default=None,
        help="시나리오 파일 경로 (생략 시 scenarios/ 폴더 전체 변환)",
    )

    parser.add_argument(
        "-f", "--format",
        choices=["ps1", "py", "yaml", "all"],
        default="yaml",
        help="출력 형식 (기본: yaml — Execution Service 연동용)",
    )

    parser.add_argument(
        "-p", "--platform",
        choices=["windows", "linux", "macos"],
        default="windows",
        help="타겟 플랫폼 (기본: windows)",
    )

    parser.add_argument(
        "-o", "--output-dir",
        default=None,
        help=f"출력 디렉토리 (기본: output/)",
    )

    args = parser.parse_args()

    if args.input is None:
        # scenarios 폴더 전체 변환
        convert_all(
            output_format=args.format,
            platform=args.platform,
            output_dir=args.output_dir,
        )
    else:
        # 단일 파일 변환
        input_path = args.input
        if not os.path.isabs(input_path):
            # scenarios/ 폴더 내에서 먼저 찾기
            scenario_path = os.path.join(SCENARIOS_DIR, input_path)
            if os.path.exists(scenario_path):
                input_path = scenario_path
            elif not os.path.exists(input_path):
                print(f"[ERROR] 파일을 찾을 수 없습니다: {input_path}", file=sys.stderr)
                sys.exit(1)

        convert_file(
            input_path,
            output_format=args.format,
            platform=args.platform,
            output_dir=args.output_dir,
        )


if __name__ == "__main__":
    main()
