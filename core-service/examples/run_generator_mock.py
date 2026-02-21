#!/usr/bin/env python3
"""
ScenarioGenerator Mock 모드 실행 예제
LLM 없이 테스트용 시나리오를 생성합니다.
"""

import sys
import json
from pathlib import Path

# 프로젝트 경로 추가
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / "core-service" / "src"))
sys.path.insert(0, str(project_root / "shared"))

from generator.scenario_generator import ScenarioGenerator
from models import TTP
import logging

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def load_ttps_from_database(limit: int = 20) -> list[TTP]:
    """TTP 데이터베이스에서 로드"""
    ttp_db_path = project_root / "core-service/data/attack/ttp_database.json"

    if not ttp_db_path.exists():
        raise FileNotFoundError(
            f"TTP database not found: {ttp_db_path}\n"
            f"Run 'python core-service/examples/run_collector.py' first"
        )

    with open(ttp_db_path, 'r', encoding='utf-8') as f:
        ttp_data = json.load(f)

    ttps = []
    for ttp_id, data in list(ttp_data.items())[:limit]:
        ttp = TTP(
            technique_id=ttp_id,
            name=data['name'],
            tactics=data['tactics'],
            platforms=data['platforms'],
            description=data['description'],
            data_sources=data.get('data_sources'),
            detection=data.get('detection')
        )
        ttps.append(ttp)

    return ttps


def main():
    """ScenarioGenerator Mock 모드 실행"""

    print("""
╔══════════════════════════════════════════════════════════════╗
║         Scenario Generator (Mock Mode - No LLM)              ║
╚══════════════════════════════════════════════════════════════╝

Mock 모드는 실제 LLM 없이 테스트용 시나리오를 생성합니다.
메모리가 부족하거나 LLM이 불안정할 때 사용하세요.
""")

    # 1. Generator 초기화 (Mock 모드)
    print("\n[1/4] Initializing Generator (Mock Mode)...")
    generator = ScenarioGenerator(use_mock=True)
    logger.info("✓ Generator initialized in Mock mode")

    # 2. TTP 로드
    print("\n[2/4] Loading TTPs from database...")
    ttps = load_ttps_from_database(limit=20)
    logger.info(f"✓ Loaded {len(ttps)} TTPs")

    # 3. 시나리오 생성
    print("\n[3/4] Generating mock scenario...")

    # 사용자 입력
    objective = input("\n공격 목표 [기본값: privilege escalation on Linux server]: ").strip()
    objective = objective or "privilege escalation on Linux server"

    num_steps = input("시나리오 단계 수 [기본값: 5]: ").strip()
    num_steps = int(num_steps) if num_steps else 5

    logger.info(f"Generating mock scenario: '{objective}' with {num_steps} steps...")

    scenario = generator.generate_scenario(
        objective=objective,
        ttps=ttps,
        num_steps=num_steps
    )

    logger.info(f"✓ Mock scenario generated: '{scenario.scenario_name}'")

    # 4. 결과 출력
    print("\n[4/4] Generated Scenario (Mock):")
    print("="*70)
    print(f"Name: {scenario.scenario_name}")
    print(f"Description: {scenario.description}")
    print(f"\nSteps ({len(scenario.steps)}):")

    for i, step in enumerate(scenario.steps, 1):
        print(f"\n  {i}. {step.technique}")
        print(f"     {step.description[:100]}...")
        if step.parameters:
            print(f"     Parameters: {step.parameters}")

    print("\n" + "="*70)

    # 5. JSON 저장
    output_dir = project_root / "core-service/data/scenarios"
    output_dir.mkdir(parents=True, exist_ok=True)

    filename = objective.replace(" ", "_")[:30] + "_mock.json"
    output_path = output_dir / filename

    scenario_dict = {
        'scenario_name': scenario.scenario_name,
        'description': scenario.description,
        'steps': [
            {
                'description': step.description,
                'technique': step.technique,
                'parameters': step.parameters
            }
            for step in scenario.steps
        ]
    }

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(scenario_dict, f, indent=2, ensure_ascii=False)

    logger.info(f"✓ Mock scenario saved to: {output_path}")

    print("""
\n✓ Mock mode execution completed successfully!

참고:
  - Mock 모드는 TTP를 순서대로 사용하여 시나리오를 생성합니다.
  - 실제 LLM처럼 지능적으로 선택하지는 않지만, 구조는 동일합니다.
  - 실제 LLM을 사용하려면 메모리를 확보하거나 더 작은 모델을 사용하세요.
""")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n✗ Interrupted by user")
        sys.exit(1)
    except Exception as e:
        logger.error(f"✗ Generator failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
