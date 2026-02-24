#!/usr/bin/env python3
"""
ScenarioGenerator 실행 예제
LLM을 사용하여 공격 시나리오를 생성합니다.
"""

import sys
import json
from pathlib import Path

# 프로젝트 경로 추가
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))  # 프로젝트 루트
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
    ttp_entries = ttp_data.get('by_id', ttp_data)
    for ttp_id, data in list(ttp_entries.items())[:limit]:
        ttp = TTP(
            technique_id=ttp_id,
            name=data['name'],
            tactics=[t['shortname'] if isinstance(t, dict) else t for t in data['tactics']],
            platforms=data['platforms'],
            description=data['description'],
            data_sources=data.get('data_sources'),
            detection=data.get('detection')
        )
        ttps.append(ttp)

    return ttps


def main():
    """ScenarioGenerator 실행"""
    import os

    print("""
╔══════════════════════════════════════════════════════════════╗
║           LLM 기반 Scenario Generator (Groq)                ║
╚══════════════════════════════════════════════════════════════╝

사용 가능한 Groq 모델:
  - llama-3.3-70b-versatile  (고품질, 권장)
  - llama-3.1-8b-instant     (빠른 응답)
  - mixtral-8x7b-32768       (긴 컨텍스트)
  - gemma2-9b-it             (경량)

API 키: GROQ_API_KEY 환경변수 또는 직접 입력
""")

    # API 키 확인
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        api_key = input("Groq API 키: ").strip()

    # 모델 선택
    model_name = input("모델 이름 [기본값: llama-3.3-70b-versatile]: ").strip() or "llama-3.3-70b-versatile"

    # 1. Generator 초기화
    print("\n[1/4] Initializing Generator...")
    generator = ScenarioGenerator(model_name=model_name, api_key=api_key)
    logger.info(f"✓ Generator initialized with Groq model: {model_name}")

    # 2. TTP 로드
    print("\n[2/4] Loading TTPs from database...")
    ttps = load_ttps_from_database(limit=50)
    logger.info(f"✓ Loaded {len(ttps)} TTPs")

    # 3. 시나리오 생성
    print("\n[3/4] Generating attack scenario...")

    # 사용자 입력
    objective = input("\n공격 목표 [기본값: privilege escalation on Linux server]: ").strip()
    objective = objective or "privilege escalation on Linux server"

    num_steps = input("시나리오 단계 수 [기본값: 5]: ").strip()
    num_steps = int(num_steps) if num_steps else 5

    logger.info(f"Generating scenario: '{objective}' with {num_steps} steps...")

    scenario = generator.generate_scenario(
        objective=objective,
        ttps=ttps,
        num_steps=num_steps,
        platform="Linux"
    )

    logger.info(f"✓ Scenario generated: '{scenario.scenario_name}'")

    # 4. 결과 출력
    print("\n[4/4] Generated Playbook:")
    print("="*70)
    print(f"Scenario: {scenario.scenario_name}")
    print(f"\nTests ({len(scenario.steps)}):")

    for i, step in enumerate(scenario.steps, 1):
        print(f"\n  {i}. [{step.technique}] (target: {step.parameters.get('target', 'victim')})")
        print(f"     Command: {step.parameters.get('command', step.description)}")
        if step.parameters.get('expected_output'):
            print(f"     Expected: {step.parameters['expected_output']}")

    print("\n" + "="*70)

    # 5. YAML 저장 (Playbook 형식)
    output_dir = project_root / "core-service/data/scenarios"
    output_dir.mkdir(parents=True, exist_ok=True)

    filename = objective.replace(" ", "_")[:30] + ".yaml"
    output_path = output_dir / filename

    playbook_dict = {
        'scenario': scenario.scenario_name,
        'tests': [
            {
                'technique': step.technique,
                'command': step.parameters.get('command', step.description),
                'target': step.parameters.get('target', 'victim'),
                **(
                    {'expected_output': step.parameters['expected_output']}
                    if step.parameters.get('expected_output')
                    else {}
                ),
            }
            for step in scenario.steps
        ]
    }

    import yaml as _yaml
    with open(output_path, 'w', encoding='utf-8') as f:
        _yaml.dump(playbook_dict, f, default_flow_style=False, allow_unicode=True, sort_keys=False)

    logger.info(f"✓ Scenario saved to: {output_path}")

    print("\n✓ Generator execution completed successfully!")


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
