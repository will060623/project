#!/usr/bin/env python3
"""
Ollama 기반 Scenario Generator 테스트 스크립트

실행 전 준비:
1. Ollama 설치: https://ollama.ai/download
2. 모델 다운로드: ollama pull llama3.3 (또는 mistral, qwen2.5 등)
3. Ollama 서비스 실행 확인: ollama list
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
sys.path.insert(0, str(project_root))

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
        logger.info("Run 'python generate_ttp_database.py' first")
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


def test_ollama_generation():
    """Ollama를 사용한 시나리오 생성 테스트"""

    # 1. 사용할 Ollama 모델 선택
    model_name = "qwen2.5:0.5b"  # 가벼운 모델 (397MB, 메모리 부족 환경용)

    logger.info(f"Initializing ScenarioGenerator with Ollama model: {model_name}")

    try:
        # 2. Generator 초기화
        generator = ScenarioGenerator(model_name=model_name, use_mock=False)
        logger.info("✓ Generator initialized successfully")

        # 3. 샘플 TTP 로드
        ttps = load_sample_ttps(limit=15)
        logger.info(f"✓ Loaded {len(ttps)} TTPs")

        # 4. 시나리오 생성
        objective = "privilege escalation and persistence on Linux server"
        num_steps = 5

        logger.info(f"Generating scenario: '{objective}' with {num_steps} steps...")

        scenario = generator.generate_scenario(
            objective=objective,
            ttps=ttps,
            num_steps=num_steps
        )

        logger.info(f"✓ Scenario generated successfully!")

        # 5. 결과 출력
        print("\n" + "="*80)
        print(f"SCENARIO: {scenario.name}")
        print("="*80)
        print(f"Objective: {scenario.objective}")
        print(f"Description: {scenario.description}")
        print(f"\nSteps ({len(scenario.steps)}):")

        for i, step in enumerate(scenario.steps, 1):
            print(f"\n{i}. [{step.stage.upper()}] {step.ttp_id}")
            print(f"   {step.description}")

        print("\n" + "="*80)

        # 6. JSON으로 저장 (선택사항)
        output_path = project_root / "core-service/data/scenarios/ollama_test_scenario.json"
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
║         Ollama 기반 Scenario Generator 테스트               ║
╚══════════════════════════════════════════════════════════════╝

사전 준비사항:
1. Ollama 설치되어 있는지 확인
   → https://ollama.ai/download

2. 모델 다운로드 (첫 실행 시)
   → ollama pull llama3.3
   → ollama pull mistral
   → ollama pull qwen2.5

3. Ollama 실행 확인
   → ollama list
   → ollama ps (실행 중인 모델 확인)

""")

    test_ollama_generation()

    print("\n✓ All tests passed!")
