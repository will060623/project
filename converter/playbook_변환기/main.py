"""Playbook 변환기 CLI."""
import argparse
import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from config import OUTPUT_DIR, SUPPORTED_FORMATS
from converter.template_mapper import TemplateMapper
from converter.playbook_assembler import PlaybookAssembler
from exporters import PowerShellExporter, PythonExporter, YamlPlaybookExporter


EXPORTERS = {
    "ps1": ("PowerShell", PowerShellExporter(), ".ps1"),
    "py": ("Python", PythonExporter(), ".py"),
    "yaml": ("YAML", YamlPlaybookExporter(), ".yaml"),
}


def cmd_convert(args):
    """DSL 파일을 playbook으로 변환."""
    dsl_path = args.dsl_file
    fmt = args.format
    output_name = args.output
    platform = args.platform

    # Playbook IR 생성
    mapper = TemplateMapper()
    assembler = PlaybookAssembler(mapper)

    print(f"DSL 파일 로드: {dsl_path}")
    playbook_ir = assembler.assemble(dsl_path, platform=platform)

    print(f"Playbook: {playbook_ir['playbook_name']}")
    print(f"Steps: {playbook_ir['total_steps']} (매핑: {playbook_ir['mapped_steps']}, 미매핑: {playbook_ir['unmapped_steps']})")
    print()

    # 출력 디렉토리 생성
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # 출력 파일명 결정
    if output_name is None:
        # DSL 파일명 기반
        base = os.path.splitext(os.path.basename(dsl_path))[0]
        output_name = base + "_playbook"

    # 출력 형식 결정
    if fmt == "all":
        formats_to_export = ["ps1", "py", "yaml"]
    else:
        formats_to_export = [fmt]

    # Export
    for fmt_key in formats_to_export:
        label, exporter, ext = EXPORTERS[fmt_key]
        filepath = os.path.join(OUTPUT_DIR, output_name + ext)
        exporter.export_to_file(playbook_ir, filepath)
        print(f"  [{label}] {filepath}")

    print(f"\n변환 완료!")


def main():
    parser = argparse.ArgumentParser(
        description="DSL + 기법 템플릿 → 실행 가능한 Playbook 변환기",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
사용 예시:
  python main.py convert scenario.yaml                  3가지 형식 전부 생성
  python main.py convert scenario.yaml --format ps1     PowerShell만
  python main.py convert scenario.yaml --format py      Python만
  python main.py convert scenario.yaml --format yaml    YAML만
  python main.py convert scenario.yaml -o my_playbook   출력 파일명 지정
        """,
    )

    subparsers = parser.add_subparsers(dest="command", help="명령")

    # convert
    conv_parser = subparsers.add_parser("convert", help="DSL → Playbook 변환")
    conv_parser.add_argument("dsl_file", help="DSL 파일 경로 (.yaml 또는 .json)")
    conv_parser.add_argument(
        "-f", "--format",
        choices=SUPPORTED_FORMATS,
        default="all",
        help="출력 형식 (기본: all)",
    )
    conv_parser.add_argument(
        "-o", "--output",
        default=None,
        help="출력 파일명 (확장자 제외)",
    )
    conv_parser.add_argument(
        "-p", "--platform",
        default="windows",
        choices=["windows", "linux", "macos"],
        help="타겟 플랫폼 (기본: windows)",
    )

    args = parser.parse_args()

    if args.command == "convert":
        cmd_convert(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
