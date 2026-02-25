#!/usr/bin/env python3
"""
ScenarioGenerator 실행 예제
LLM을 사용하여 공격 시나리오를 생성합니다.
"""

import re
import sys
import json
import yaml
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


# MITRE ATT&CK technique → kill chain phase 매핑
_PHASE_MAP = {
    'T1046': 'discovery',   'T1082': 'discovery',   'T1033': 'discovery',
    'T1083': 'discovery',   'T1087': 'discovery',   'T1518': 'discovery',
    'T1044': 'discovery',   'T1057': 'discovery',   'T1049': 'discovery',
    'T1190': 'initial-access', 'T1133': 'initial-access', 'T1078': 'initial-access',
    'T1059': 'execution',   'T1203': 'execution',   'T1106': 'execution',
    'T1548': 'privilege-escalation', 'T1134': 'privilege-escalation',
    'T1574': 'privilege-escalation', 'T1068': 'privilege-escalation',
    'T1037': 'persistence', 'T1543': 'persistence', 'T1053': 'persistence',
    'T1136': 'persistence', 'T1098': 'persistence',
    'T1110': 'credential-access', 'T1555': 'credential-access',
    'T1021': 'lateral-movement', 'T1210': 'lateral-movement',
    'T1560': 'collection',  'T1005': 'collection',
    'T1041': 'exfiltration', 'T1567': 'exfiltration',
    'T1070': 'defense-evasion', 'T1027': 'defense-evasion',
}

_PHASE_PREFIX = {
    'discovery': 'recon',       'initial-access': 'access',
    'execution': 'exec',        'privilege-escalation': 'privesc',
    'persistence': 'persist',   'credential-access': 'cred',
    'lateral-movement': 'lateral', 'collection': 'collect',
    'exfiltration': 'exfil',    'defense-evasion': 'evasion',
}


def _get_phase(technique_id: str) -> str:
    """Technique ID → kill chain phase"""
    base = technique_id.split('.')[0]
    return _PHASE_MAP.get(base, 'execution')


def _build_playbook_dict(scenario, objective: str, platform: str) -> dict:
    """Scenario 객체 → 최적 Playbook YAML dict 변환"""
    # 커맨드에서 {{VARIABLE}} 플레이스홀더 추출
    all_commands = ' '.join(
        step.parameters.get('command', '') for step in scenario.steps
    )
    template_vars = sorted(set(re.findall(r'\{\{(\w+)\}\}', all_commands)))

    # 단계별 phase 순서 추출 (중복 제거, 순서 유지)
    seen_phases = set()
    tactics = []
    for step in scenario.steps:
        phase = _get_phase(step.technique)
        if phase not in seen_phases:
            tactics.append(phase)
            seen_phases.add(phase)

    # phase별 카운터로 고유 ID 생성 (recon-01, privesc-01, ...)
    phase_counters: dict[str, int] = {}
    steps_list = []
    prev_id = None

    for i, step in enumerate(scenario.steps):
        phase = _get_phase(step.technique)
        prefix = _PHASE_PREFIX.get(phase, 'step')
        phase_counters[prefix] = phase_counters.get(prefix, 0) + 1
        step_id = f"{prefix}-{phase_counters[prefix]:02d}"

        command = step.parameters.get('command', step.description)
        expected = step.parameters.get('expected_output')

        entry = {
            'id': step_id,
            'phase': phase,
            'technique': step.technique,
            'name': command[:60] if len(command) > 60 else command,
            'target': step.parameters.get('target', 'victim'),
            'command': command,
            'expected_output': expected,
            'timeout': 30,
            'on_failure': 'stop' if i < 2 else 'continue',
        }
        if prev_id is not None:
            entry['depends_on'] = prev_id

        steps_list.append(entry)
        prev_id = step_id

    return {
        'scenario': scenario.scenario_name,
        'description': objective,
        'objective': objective.replace(' ', '_').lower(),
        'platform': platform.lower(),
        'severity': 'high',
        'tactics': tactics,
        'variables': {var: f'{var} 값' for var in template_vars},
        'tests': steps_list,
        'cleanup': [],
    }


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
    playbook_dict = _build_playbook_dict(scenario, objective, platform="Linux")

    print("\n[4/4] Generated Playbook:")
    print("="*70)
    print(f"Scenario : {playbook_dict['scenario']}")
    print(f"Tactics  : {' → '.join(playbook_dict['tactics'])}")
    if playbook_dict['variables']:
        print(f"Variables: {', '.join(playbook_dict['variables'])}")
    print(f"\nTests ({len(playbook_dict['tests'])}):")

    for step in playbook_dict['tests']:
        print(f"\n  [{step['id']}] {step['technique']} | {step['phase']} | target: {step['target']}")
        print(f"    Command : {step['command']}")
        if step.get('expected_output'):
            print(f"    Expected: {step['expected_output']}")
        deps = f" (depends: {step['depends_on']})" if step.get('depends_on') else ""
        print(f"    timeout={step['timeout']}s  on_failure={step['on_failure']}{deps}")

    print("\n" + "="*70)

    # 5. YAML 저장 (최적 Playbook 형식)
    output_dir = project_root / "core-service/data/scenarios"
    output_dir.mkdir(parents=True, exist_ok=True)

    filename = objective.replace(" ", "_")[:30] + ".yaml"
    output_path = output_dir / filename

    with open(output_path, 'w', encoding='utf-8') as f:
        yaml.dump(playbook_dict, f, default_flow_style=False, allow_unicode=True, sort_keys=False)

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
