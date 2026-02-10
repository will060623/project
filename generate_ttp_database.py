#!/usr/bin/env python3
"""
ATT&CK TTP 데이터베이스 생성 스크립트
MITRE ATT&CK 데이터를 다운로드하고 파싱하여 JSON 파일로 저장
"""

import sys
from pathlib import Path

# 프로젝트 루트를 Python 경로에 추가
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / "core-service"))

from src.collector.attack_collector import AttackCollector


def main():
    print("=" * 60)
    print("ATT&CK TTP 데이터베이스 생성")
    print("=" * 60)

    # 1. Collector 초기화
    print("\n[1/4] Collector 초기화 중...")
    collector = AttackCollector(cache_dir="core-service/data/attack")
    print("✓ Collector 초기화 완료")

    # 2. MITRE ATT&CK 데이터 다운로드
    print("\n[2/4] MITRE ATT&CK 데이터 다운로드 중...")
    print("      (GitHub에서 enterprise-attack.json 가져오는 중...)")
    try:
        data = collector.fetch_attack_data(source='stix')
        print(f"✓ 데이터 다운로드 완료")
    except Exception as e:
        print(f"✗ 다운로드 실패: {e}")
        return 1

    # 3. TTP 파싱
    print("\n[3/4] TTP 파싱 중...")
    ttps = collector.parse_techniques(data)
    print(f"✓ 총 {len(ttps)}개 기법 파싱 완료")

    # 4. JSON 파일로 저장
    print("\n[4/4] TTP 데이터베이스 JSON 파일 생성 중...")
    output_path = "core-service/data/attack/ttp_database.json"
    collector.export_to_json(output_path)
    print(f"✓ {output_path} 생성 완료")

    # 결과 통계
    print("\n" + "=" * 60)
    print("생성 결과 통계")
    print("=" * 60)
    print(f"전체 TTP 개수:        {len(ttps):,}개")

    # 전술별 통계
    tactics = {}
    for ttp in ttps:
        for tactic in ttp.tactics:
            tactics[tactic] = tactics.get(tactic, 0) + 1

    print(f"\n주요 전술별 기법 수:")
    for tactic in sorted(tactics.keys()):
        print(f"  - {tactic:25s}: {tactics[tactic]:3d}개")

    # 플랫폼별 통계
    print(f"\n플랫폼별 기법 수:")
    print(f"  - Windows:    {len(collector.filter_by_platform('Windows')):3d}개")
    print(f"  - Linux:      {len(collector.filter_by_platform('Linux')):3d}개")
    print(f"  - macOS:      {len(collector.filter_by_platform('macOS')):3d}개")

    print("\n" + "=" * 60)
    print("✅ TTP 데이터베이스 생성 완료!")
    print("=" * 60)

    return 0


if __name__ == "__main__":
    sys.exit(main())
