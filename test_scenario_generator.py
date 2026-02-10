#!/usr/bin/env python3
"""
Scenario Generator 동작 확인 스크립트
ATT&CK Collector로 수집한 TTP를 기반으로 시나리오 생성
"""

import sys
import json
from pathlib import Path

# 프로젝트 루트를 Python 경로에 추가
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / "core-service"))

from shared.models import TTP
from src.generator.scenario_generator import ScenarioGenerator


def main():
    print("=" * 60)
    print("Scenario Generator 테스트")
    print("=" * 60)

    # 1. TTP 데이터베이스 로드
    print("\n[1/3] TTP 데이터베이스 로드 중...")
    ttp_db_path = "core-service/data/attack/ttp_database.json"

    try:
        with open(ttp_db_path, 'r') as f:
            ttp_data = json.load(f)
        print(f"✓ {len(ttp_data)}개 TTP 로드 완료")
    except FileNotFoundError:
        print(f"✗ {ttp_db_path} 파일을 찾을 수 없습니다.")
        print("먼저 generate_ttp_database.py를 실행하세요.")
        return 1

    # 2. Ransomware 공격에 적합한 TTP 필터링
    print("\n[2/3] Ransomware 공격용 TTP 필터링 중...")
    ttps = []
    for ttp_id, ttp_info in ttp_data.items():
        ttps.append(TTP(
            technique_id=ttp_id,
            name=ttp_info['name'],
            tactics=ttp_info['tactics'],
            platforms=ttp_info['platforms'],
            description=ttp_info['description'],
            data_sources=ttp_info.get('data_sources'),
            detection=ttp_info.get('detection')
        ))

    # Windows 플랫폼만 필터링
    windows_ttps = [ttp for ttp in ttps if 'Windows' in ttp.platforms]
    print(f"✓ Windows용 TTP {len(windows_ttps)}개 필터링 완료")

    # 3. Scenario Generator로 시나리오 생성
    print("\n[3/3] Ransomware 공격 시나리오 생성 중...")
    generator = ScenarioGenerator(use_mock=True)

    # Ransomware에 적합한 TTP 선택 (Initial Access → Execution → Impact)
    selected_ttps = []

    # Initial Access
    for ttp in windows_ttps:
        if 'initial-access' in ttp.tactics:
            selected_ttps.append(ttp)
            break

    # Execution
    for ttp in windows_ttps:
        if 'execution' in ttp.tactics and 'powershell' in ttp.name.lower():
            selected_ttps.append(ttp)
            break

    # Persistence
    for ttp in windows_ttps:
        if 'persistence' in ttp.tactics:
            selected_ttps.append(ttp)
            break

    # Impact (Data Encrypted)
    for ttp in windows_ttps:
        if 'impact' in ttp.tactics and 'encrypt' in ttp.description.lower():
            selected_ttps.append(ttp)
            break

    print(f"선택된 TTP: {len(selected_ttps)}개")
    for ttp in selected_ttps:
        print(f"  - {ttp.technique_id}: {ttp.name} ({', '.join(ttp.tactics)})")

    # 시나리오 생성
    scenario = generator.generate_scenario(
        objective="ransomware attack",
        ttps=selected_ttps,
        num_steps=len(selected_ttps)
    )

    # 검증
    is_valid = generator.validate_scenario(scenario)

    print("\n" + "=" * 60)
    print("생성된 시나리오")
    print("=" * 60)
    print(f"이름:        {scenario.name}")
    print(f"목표:        {scenario.objective}")
    print(f"설명:        {scenario.description}")
    print(f"단계 수:     {len(scenario.steps)}개")
    print(f"검증 결과:   {'✓ 유효' if is_valid else '✗ 무효'}")

    print("\n단계별 상세:")
    for i, step in enumerate(scenario.steps, 1):
        print(f"\n  [{i}] {step.stage.upper()}")
        print(f"      TTP: {step.ttp_id}")
        print(f"      설명: {step.description[:80]}...")

    print("\n" + "=" * 60)
    print("✅ Scenario Generator 테스트 완료!")
    print("=" * 60)

    return 0


if __name__ == "__main__":
    sys.exit(main())
