#!/usr/bin/env python3
"""
Mock 모드 Scenario Generator 테스트 (LLM 불필요)
"""

import sys
import json
from pathlib import Path

# 프로젝트 루트를 Python 경로에 추가
project_root = Path(__file__).parent.parent.parent
core_service_path = project_root / "core-service" / "src"
shared_path = project_root / "shared"
sys.path.insert(0, str(core_service_path))
sys.path.insert(0, str(shared_path))

from generator.scenario_generator import ScenarioGenerator
from models import TTP
import logging

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def load_sample_ttps(limit: int = 10) -> list[TTP]:
    """TTP 데이터베이스에서 샘플 로드"""
    ttp_db_path = project_root / "core-service/data/attack/ttp_database.json"

    if not ttp_db_path.exists():
        logger.error(f"TTP database not found: {ttp_db_path}")
        sys.exit(1)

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

    logger.info(f"Loaded {len(ttps)} sample TTPs")
    return ttps


def test_mock_generation():
    """Mock 모드로 시나리오 생성 테스트"""

    logger.info("Initializing ScenarioGenerator in MOCK mode (no LLM required)")

    try:
        # Mock 모드로 Generator 초기화 (LLM 불필요)
        generator = ScenarioGenerator(use_mock=True)
        logger.info("✓ Generator initialized successfully in MOCK mode")

        # 샘플 TTP 로드
        ttps = load_sample_ttps(limit=15)
        logger.info(f"✓ Loaded {len(ttps)} TTPs")

        # 시나리오 생성
        objective = "privilege escalation and persistence on Linux server"
        num_steps = 5

        logger.info(f"Generating scenario: '{objective}' with {num_steps} steps...")

        scenario = generator.generate_scenario(
            objective=objective,
            ttps=ttps,
            num_steps=num_steps
        )

        logger.info(f"✓ Scenario generated successfully!")

        # 결과 출력
        print("\n" + "="*80)
        print(f"SCENARIO: {scenario.name}")
        print("="*80)
        print(f"Objective: {scenario.objective}")
        print(f"Description: {scenario.description}")
        print(f"\nSteps ({len(scenario.steps)}):")

        for i, step in enumerate(scenario.steps, 1):
            print(f"\n{i}. [{step.stage.upper()}] {step.ttp_id}")
            print(f"   {step.description[:100]}...")

        print("\n" + "="*80)

        # JSON으로 저장
        output_path = project_root / "core-service/data/scenarios/mock_test_scenario.json"
        output_path.parent.mkdir(parents=True, exist_ok=True)

        scenario_dict = {
            'name': scenario.name,
            'description': scenario.description,
            'objective': scenario.objective,
            'steps': [
                {
                    'stage': step.stage,
                    'ttp': step.ttp_id,
                    'description': step.description
                }
                for step in scenario.steps
            ]
        }

        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(scenario_dict, f, indent=2, ensure_ascii=False)

        logger.info(f"✓ Scenario saved to: {output_path}")

    except Exception as e:
        logger.error(f"✗ Test failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    print("""
╔══════════════════════════════════════════════════════════════╗
║         Mock 모드 Scenario Generator 테스트                 ║
║         (LLM 없이 기능 테스트 가능)                         ║
╚══════════════════════════════════════════════════════════════╝

Mock 모드 특징:
- ✓ LLM 불필요 (메모리 부족 환경에서도 실행 가능)
- ✓ 빠른 테스트 (즉시 응답)
- ✓ 코드 로직 검증
- ✗ 실제 AI 생성 시나리오는 아님

실제 LLM을 사용하려면:
- 더 많은 메모리 (최소 4GB RAM)
- 또는 외부 API 사용 (OpenAI, Anthropic 등)

""")

    test_mock_generation()

    print("\n✓ All tests passed!")
