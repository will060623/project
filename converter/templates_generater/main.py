"""템플릿 자동 생성기 CLI."""
import argparse
import json
import shutil
import sys
import os

# 프로젝트 루트를 sys.path에 추가
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from config import TARGET_TECHNIQUES, ATOMIC_CACHE_DIR, DB_PATH
from llm import DirectMerger
from generator import TemplateBuilder
from storage import SQLiteStore


def cmd_generate(args):
    """템플릿 생성."""
    store = SQLiteStore()
    llm_adapter = DirectMerger()
    builder = TemplateBuilder(llm_adapter, store)

    if args.technique_id:
        # 단일 기법
        tid = args.technique_id
        print(f"단일 기법 생성: {tid}")
        result = builder.build_one(tid, no_cache=args.no_cache)
        if result:
            print(f"\n성공: {result['technique_name']}")
            print(f"  Atomic tests: {len(result['atomic_tests'])}")
            print(f"  DB 저장 완료: {DB_PATH}")
        else:
            print(f"\n실패: {tid}")
            sys.exit(1)
    else:
        # 전체 생성
        print(f"대상 기법 {len(TARGET_TECHNIQUES)}개 템플릿 생성 시작\n")
        stats = builder.build_all(no_cache=args.no_cache)
        print(f"\n{'='*50}")
        print(f"생성 완료:")
        print(f"  성공: {stats['success']}/{stats['total']}")
        print(f"  스킵: {stats['skipped']}")
        print(f"  실패: {stats['failed']}")
        print(f"  DB: {DB_PATH}")


def cmd_list(args):
    """저장된 템플릿 목록."""
    store = SQLiteStore()
    templates = store.list_templates()

    if not templates:
        print("저장된 템플릿이 없습니다.")
        return

    print(f"{'ID':<14} {'이름':<50} {'Tactic':<25} {'Tests':>5}")
    print("-" * 98)
    for t in templates:
        name = t["technique_name"][:48]
        tactic = t["tactic_name"][:23]
        print(
            f"{t['technique_id']:<14} {name:<50} {tactic:<25} "
            f"{t['atomic_test_count']:>5}"
        )
    print(f"\n총 {len(templates)}개 템플릿")


def cmd_export(args):
    """특정 기법 템플릿 JSON 출력."""
    store = SQLiteStore()
    template = store.get_template(args.technique_id)

    if template is None:
        print(f"템플릿 없음: {args.technique_id}")
        sys.exit(1)

    print(json.dumps(template, ensure_ascii=False, indent=2))


def cmd_stats(args):
    """DB 통계."""
    store = SQLiteStore()
    stats = store.get_stats()

    print(f"총 템플릿 수: {stats['total_templates']}")
    print(f"총 Atomic Tests 수: {stats['total_atomic_tests']}")

    if stats["by_tactic"]:
        print(f"\nTactic별 분포:")
        for tactic, count in stats["by_tactic"].items():
            print(f"  {tactic:<30} {count}개")

    if stats["by_mode"]:
        print(f"\n생성 모드별:")
        for mode, count in stats["by_mode"].items():
            print(f"  {mode:<20} {count}개")


def main():
    parser = argparse.ArgumentParser(
        description="MITRE ATT&CK 기법별 템플릿 자동 생성기",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
사용 예시:
  python main.py generate              전체 기법 템플릿 생성
  python main.py generate T1059.001    단일 기법 생성
  python main.py list                  저장된 템플릿 목록
  python main.py export T1059.001      템플릿 JSON 출력
  python main.py stats                 DB 통계
        """,
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Atomic Red Team YAML 캐시 무시, 재다운로드",
    )

    subparsers = parser.add_subparsers(dest="command", help="명령")

    # generate
    gen_parser = subparsers.add_parser("generate", help="템플릿 생성")
    gen_parser.add_argument(
        "technique_id",
        nargs="?",
        default=None,
        help="특정 기법 ID (생략 시 전체 생성)",
    )

    # list
    subparsers.add_parser("list", help="저장된 템플릿 목록")

    # export
    exp_parser = subparsers.add_parser("export", help="템플릿 JSON 출력")
    exp_parser.add_argument("technique_id", help="기법 ID")

    # stats
    subparsers.add_parser("stats", help="DB 통계")

    args = parser.parse_args()

    if args.command == "generate":
        if args.no_cache and os.path.exists(ATOMIC_CACHE_DIR):
            shutil.rmtree(ATOMIC_CACHE_DIR)
            print("캐시 삭제 완료")
        cmd_generate(args)
    elif args.command == "list":
        cmd_list(args)
    elif args.command == "export":
        cmd_export(args)
    elif args.command == "stats":
        cmd_stats(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
