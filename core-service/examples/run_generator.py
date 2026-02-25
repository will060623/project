#!/usr/bin/env python3
"""
ScenarioGenerator 실행 예제
LLM을 사용하여 공격 시나리오를 생성합니다.
"""

import re
import sys
import json
import uuid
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

def _get_phase(technique_id: str) -> str:
    """Technique ID → kill chain phase"""
    base = technique_id.split('.')[0]
    return _PHASE_MAP.get(base, 'execution')


# 사전 설치 확인이 필요한 외부 도구 목록
_EXTERNAL_TOOLS = {'nmap', 'curl', 'wget', 'sshpass', 'nc', 'netcat', 'python3', 'python', 'tar', 'find'}


def _build_atomic_dict(scenario, objective: str, platform: str) -> dict:
    """Scenario 객체 → Atomic Red Team YAML dict 변환"""
    # 전체 커맨드에서 {{VARIABLE}} 플레이스홀더 추출
    all_commands = ' '.join(
        step.parameters.get('command', '') for step in scenario.steps
    )
    all_vars = sorted(set(re.findall(r'\{\{(\w+)\}\}', all_commands)))

    # 전체 변수 선언 (Atomic Red Team: #{variable} 문법)
    global_input_args = {
        var.lower(): {
            'description': var,
            'type': 'string',
            'default': f'<{var}>',
        }
        for var in all_vars
    }

    # 각 테스트에 UUID 사전 생성 (depends_on 참조용)
    guids = [str(uuid.uuid4()) for _ in scenario.steps]

    atomic_tests = []
    for i, step in enumerate(scenario.steps):
        command = step.parameters.get('command', step.description)
        expected = step.parameters.get('expected_output')
        target = step.parameters.get('target', 'victim')
        phase = _get_phase(step.technique)
        elevation_required = bool(re.search(r'\bsudo\b', command))

        # {{VAR}} → #{var} (Atomic Red Team 변수 문법으로 변환)
        atomic_command = re.sub(
            r'\{\{(\w+)\}\}',
            lambda m: f'#{{{m.group(1).lower()}}}',
            command
        )

        # 이 테스트에서 실제 사용하는 변수만 input_arguments에 포함
        test_vars = sorted(set(re.findall(r'\{\{(\w+)\}\}', command)))
        test_input_args = {
            var.lower(): global_input_args[var.lower()]
            for var in test_vars
        }

        # 외부 도구 사전 조건 확인
        first_cmd = command.strip().split()[0].lstrip('(') if command.strip() else ''
        dependencies = []
        if first_cmd in _EXTERNAL_TOOLS:
            dependencies.append({
                'description': f'{first_cmd} must be installed',
                'prereq_command': f'which {first_cmd}',
                'get_prereq_command': f'apt-get install -y {first_cmd} 2>/dev/null || true',
            })

        test = {
            'name': command[:60] if len(command) > 60 else command,
            'auto_generated_guid': guids[i],
            'description': f'[{phase}] {step.technique} — {command}',
            'attack_technique': step.technique,
            'supported_platforms': [platform.lower()],
            'input_arguments': test_input_args,
            'executor': {
                'name': 'sh',
                'target': target,
                'elevation_required': elevation_required,
                'command': atomic_command + '\n',
                'cleanup_command': '',
            },
        }

        if expected is not None:
            test['expected_output'] = expected
        if i > 0:
            test['depends_on'] = guids[i - 1]
        if dependencies:
            test['dependencies'] = dependencies

        atomic_tests.append(test)

    return {
        'scenario': scenario.scenario_name,
        'description': objective,
        'platform': platform.lower(),
        'atomic_tests': atomic_tests,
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
    atomic_dict = _build_atomic_dict(scenario, objective, platform="Linux")

    print("\n[4/4] Generated Atomic Red Team Playbook:")
    print("="*70)
    print(f"Scenario : {atomic_dict['scenario']}")
    print(f"Platform : {atomic_dict['platform']}")
    print(f"\nAtomic Tests ({len(atomic_dict['atomic_tests'])}):")

    for test in atomic_dict['atomic_tests']:
        print(f"\n  [{test['attack_technique']}] {test['name']}")
        print(f"    GUID   : {test['auto_generated_guid']}")
        print(f"    Target : {test['executor']['target']}  elevation={test['executor']['elevation_required']}")
        print(f"    Command: {test['executor']['command'].strip()}")
        if test.get('expected_output'):
            print(f"    Expected: {test['expected_output']}")
        if test.get('depends_on'):
            print(f"    Depends: {test['depends_on']}")
        if test.get('dependencies'):
            print(f"    Prereq : {test['dependencies'][0]['prereq_command']}")

    print("\n" + "="*70)

    # 5. YAML 저장 (Atomic Red Team 형식)
    output_dir = project_root / "core-service/data/scenarios"
    output_dir.mkdir(parents=True, exist_ok=True)

    filename = objective.replace(" ", "_")[:30] + ".yaml"
    output_path = output_dir / filename

    with open(output_path, 'w', encoding='utf-8') as f:
        yaml.dump(atomic_dict, f, default_flow_style=False, allow_unicode=True, sort_keys=False)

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
