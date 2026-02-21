#!/usr/bin/env python3
"""
통합 파이프라인: Collector → Generator
ATT&CK 데이터 수집부터 시나리오 생성까지 자동화
"""

import sys
import json
from pathlib import Path

# 프로젝트 경로 추가
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))  # 프로젝트 루트
sys.path.insert(0, str(project_root / "core-service" / "src"))
sys.path.insert(0, str(project_root / "shared"))

from collector.attack_collector import AttackCollector
from generator.scenario_generator import ScenarioGenerator
from models import TTP
import logging

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def run_collector(cache_dir: Path) -> list[TTP]:
    """Step 1: ATT&CK 데이터 수집 및 파싱"""

    print("\n" + "="*70)
    print("STEP 1: ATT&CK Data Collection")
    print("="*70)

    # Collector 초기화
    collector = AttackCollector(cache_dir=str(cache_dir))
    logger.info(f"✓ Collector initialized")

    # 데이터 가져오기
    cache_file = cache_dir / "enterprise-attack.json"
    if cache_file.exists():
        logger.info(f"Using cached data: {cache_file}")
        raw_data = collector.fetch_attack_data(source='local')
    else:
        logger.info("Downloading ATT&CK data from MITRE...")
        raw_data = collector.fetch_attack_data(source='stix')

    # TTP 파싱
    ttps = collector.parse_techniques(raw_data)
    logger.info(f"✓ Parsed {len(ttps)} Linux techniques")

    # JSON 내보내기
    output_path = cache_dir / "ttp_database.json"
    collector.export_to_json(str(output_path))
    logger.info(f"✓ Exported to {output_path}")

    return ttps


def run_generator(ttps: list[TTP], objective: str, num_steps: int,
                  model_name: str, use_mock: bool = False) -> dict:
    """Step 2: 시나리오 생성"""

    print("\n" + "="*70)
    print("STEP 2: Scenario Generation")
    print("="*70)

    # Generator 초기화
    generator = ScenarioGenerator(model_name=model_name, use_mock=False)
    logger.info(f"✓ Generator initialized with Ollama model: {model_name}")

    # 시나리오 생성
    logger.info(f"Generating scenario: '{objective}' with {num_steps} steps...")
    scenario = generator.generate_scenario(
        objective=objective,
        ttps=ttps[:20],  # 처음 20개 TTP 사용
        num_steps=num_steps
    )

    logger.info(f"✓ Scenario generated: '{scenario.name}'")

    # 결과 변환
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

    return scenario_dict


def main():
    """통합 파이프라인 실행"""

    print("""
╔══════════════════════════════════════════════════════════════╗
║        Attack Simulator Pipeline (Collector → Generator)    ║
╚══════════════════════════════════════════════════════════════╝
""")

    # 설정
    cache_dir = project_root / "core-service" / "data" / "attack"
    cache_dir.mkdir(parents=True, exist_ok=True)

    # 사용자 입력
    print("\n[Configuration]")

    # Collector 스킵 여부
    skip_collector = input("Skip collector? (TTP DB already exists) [y/N]: ").strip().lower() == 'y'

    # Ollama 모델 선택
    print("\nAvailable Ollama models: qwen2.5:0.5b, llama3.2, mistral")
    model_name = input("Model name [default: qwen2.5:0.5b]: ").strip() or "qwen2.5:0.5b"

    # 시나리오 설정
    objective = input("\nAttack objective [default: data exfiltration from Linux server]: ").strip()
    objective = objective or "data exfiltration from Linux server"

    num_steps = input("Number of steps [default: 5]: ").strip()
    num_steps = int(num_steps) if num_steps else 5

    # ===== Pipeline 실행 =====

    # Step 1: Collector
    if skip_collector:
        print("\n✓ Skipping collector (loading from cache)")
        ttp_db_path = cache_dir / "ttp_database.json"

        if not ttp_db_path.exists():
            logger.error(f"TTP database not found: {ttp_db_path}")
            logger.info("Please run collector first or disable skip option")
            sys.exit(1)

        with open(ttp_db_path, 'r', encoding='utf-8') as f:
            ttp_data = json.load(f)

        ttps = []
        for ttp_id, data in ttp_data.items():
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

        logger.info(f"Loaded {len(ttps)} TTPs from database")
    else:
        ttps = run_collector(cache_dir)

    # Step 2: Generator
    scenario_dict = run_generator(
        ttps=ttps,
        objective=objective,
        num_steps=num_steps,
        model_name=model_name,
        use_mock=False
    )

    # ===== 결과 출력 및 저장 =====

    print("\n" + "="*70)
    print("GENERATED SCENARIO")
    print("="*70)
    print(f"Name: {scenario_dict['name']}")
    print(f"Objective: {scenario_dict['objective']}")
    print(f"Description: {scenario_dict['description']}")
    print(f"\nSteps ({len(scenario_dict['steps'])}):")

    for i, step in enumerate(scenario_dict['steps'], 1):
        print(f"\n  {i}. [{step['stage'].upper()}] {step['ttp']}")
        print(f"     {step['description'][:80]}...")

    print("\n" + "="*70)

    # 저장
    output_dir = project_root / "core-service/data/scenarios"
    output_dir.mkdir(parents=True, exist_ok=True)

    filename = objective.replace(" ", "_")[:30] + ".json"
    output_path = output_dir / filename

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(scenario_dict, f, indent=2, ensure_ascii=False)

    logger.info(f"✓ Scenario saved to: {output_path}")

    print("\n✓ Pipeline execution completed successfully!")
    print(f"\nOutput files:")
    print(f"  - TTP Database: {cache_dir / 'ttp_database.json'}")
    print(f"  - Scenario: {output_path}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n✗ Interrupted by user")
        sys.exit(1)
    except Exception as e:
        logger.error(f"✗ Pipeline failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
