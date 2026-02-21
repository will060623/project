#!/usr/bin/env python3
"""
AttackCollector 실행 예제
MITRE ATT&CK 데이터를 수집하고 TTP 데이터베이스를 생성합니다.
"""

import sys
from pathlib import Path

# 프로젝트 경로 추가
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))  # 프로젝트 루트
sys.path.insert(0, str(project_root / "core-service" / "src"))
sys.path.insert(0, str(project_root / "shared"))

from collector.attack_collector import AttackCollector
import logging

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def main():
    """AttackCollector 실행"""

    print("""
╔══════════════════════════════════════════════════════════════╗
║              MITRE ATT&CK Collector                         ║
╚══════════════════════════════════════════════════════════════╝
""")

    # 1. Collector 초기화
    cache_dir = project_root / "core-service" / "data" / "attack"
    collector = AttackCollector(cache_dir=str(cache_dir))
    logger.info(f"✓ Collector initialized (cache: {cache_dir})")

    # 2. ATT&CK 데이터 가져오기
    print("\n[1/4] Fetching ATT&CK data...")

    # 로컬 캐시가 있으면 사용, 없으면 원격에서 다운로드
    cache_file = cache_dir / "enterprise-attack.json"
    if cache_file.exists():
        logger.info(f"Using cached data: {cache_file}")
        raw_data = collector.fetch_attack_data(source='local')
    else:
        logger.info("Downloading ATT&CK data from MITRE...")
        raw_data = collector.fetch_attack_data(source='stix')

    logger.info(f"✓ Loaded {len(raw_data.get('objects', []))} objects")

    # 3. TTP 파싱 (Linux 플랫폼만)
    print("\n[2/4] Parsing techniques (Linux only)...")
    ttps = collector.parse_techniques(raw_data)
    logger.info(f"✓ Parsed {len(ttps)} Linux techniques")

    # 4. 통계 출력
    print("\n[3/4] Statistics:")
    print(f"  Total TTPs: {len(ttps)}")

    # Tactic별 분포
    from collections import Counter
    tactic_counts = Counter()
    for ttp in ttps:
        for tactic in ttp.tactics:
            tactic_counts[tactic] += 1

    print(f"\n  Top 5 Tactics:")
    for tactic, count in tactic_counts.most_common(5):
        print(f"    - {tactic}: {count}")

    # 5. JSON 내보내기
    print("\n[4/4] Exporting to JSON...")
    output_path = cache_dir / "ttp_database.json"
    collector.export_to_json(str(output_path))
    logger.info(f"✓ Exported to {output_path}")

    # 6. 필터링 예제
    print("\n[Extra] Filtering examples:")

    # Tactic 필터링
    persistence_ttps = collector.filter_by_tactic('persistence')
    print(f"  - Persistence techniques: {len(persistence_ttps)}")

    # 샘플 출력
    print("\n  Sample TTPs:")
    for ttp in ttps[:3]:
        print(f"    {ttp.technique_id}: {ttp.name}")
        print(f"      Tactics: {', '.join(ttp.tactics)}")

    print("\n" + "="*70)
    print("✓ Collector execution completed successfully!")
    print("="*70)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        logger.error(f"✗ Collector failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
