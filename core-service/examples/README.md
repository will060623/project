# Collector & Generator 사용 가이드

이 디렉토리에는 AttackCollector와 ScenarioGenerator를 실행하는 예제 스크립트가 있습니다.

## 📁 파일 구성

| 파일 | 설명 | 용도 |
|------|------|------|
| `run_collector.py` | AttackCollector 단독 실행 | MITRE ATT&CK 데이터 수집 |
| `run_generator.py` | ScenarioGenerator 단독 실행 | 공격 시나리오 생성 |
| `run_pipeline.py` | 통합 파이프라인 | Collector → Generator 자동화 |
| `test_ollama_generator.py` | Ollama 통합 테스트 | LLM 연동 확인 |
| `test_mock_generator.py` | Mock 모드 테스트 | LLM 없이 기능 테스트 |

## 🚀 빠른 시작

### 1. AttackCollector만 실행 (데이터 수집)

```bash
cd /data/cddpt/lab_project
python core-service/examples/run_collector.py
```

**출력:**
- MITRE ATT&CK STIX JSON 다운로드
- Linux 플랫폼 TTP 파싱 (407개)
- `core-service/data/attack/ttp_database.json` 생성
- 통계 출력 (Tactic별 분포)

**실행 시간:** ~10초 (로컬 캐시), ~30초 (원격 다운로드)

---

### 2. ScenarioGenerator만 실행 (시나리오 생성)

```bash
cd /data/cddpt/lab_project
python core-service/examples/run_generator.py
```

**대화형 옵션:**
1. 모드 선택: Ollama (1) 또는 Mock (2)
2. 모델 선택: `qwen2.5:0.5b` (기본값)
3. 공격 목표 입력: 예) "privilege escalation on Linux server"
4. 단계 수 입력: 5 (기본값)

**출력:**
- 생성된 시나리오 출력
- `core-service/data/scenarios/<objective>.json` 저장

**실행 시간:** ~20초 (Ollama), ~1초 (Mock)

---

### 3. 통합 파이프라인 실행 (전체 자동화)

```bash
cd /data/cddpt/lab_project
python core-service/examples/run_pipeline.py
```

**대화형 옵션:**
1. Collector 스킵 여부 (TTP DB가 이미 있으면 `y`)
2. Mock 모드 사용 여부 (`n` = Ollama 사용)
3. 모델 선택 (기본값: `qwen2.5:0.5b`)
4. 공격 목표 입력
5. 단계 수 입력

**출력:**
- TTP 데이터베이스 (있으면 스킵 가능)
- 생성된 시나리오
- 두 파일 모두 저장

**실행 시간:** ~30초 (전체), ~20초 (Collector 스킵 시)

---

## 📖 상세 사용법

### Option 1: 기본 사용 (대화형)

가장 간단한 방법입니다. 스크립트를 실행하면 필요한 정보를 묻습니다.

```bash
# 통합 파이프라인 (추천)
python core-service/examples/run_pipeline.py
```

**예제 실행 과정:**
```
Skip collector? (TTP DB already exists) [y/N]: y
Use mock mode? (no LLM) [y/N]: n
Model name [default: qwen2.5:0.5b]: [Enter]
Attack objective [default: data exfiltration from Linux server]: ransomware attack
Number of steps [default: 5]: 7
```

### Option 2: Python 코드로 직접 사용

스크립트 없이 Python 코드에서 직접 사용하려면:

```python
import sys
from pathlib import Path

# 경로 설정
project_root = Path("/data/cddpt/lab_project")
sys.path.insert(0, str(project_root / "core-service" / "src"))
sys.path.insert(0, str(project_root / "shared"))

from collector.attack_collector import AttackCollector
from generator.scenario_generator import ScenarioGenerator

# 1. Collector 사용
collector = AttackCollector(cache_dir="core-service/data/attack")
raw_data = collector.fetch_attack_data(source='local')  # 또는 'stix'
ttps = collector.parse_techniques(raw_data)
print(f"Loaded {len(ttps)} TTPs")

# 2. Generator 사용 (Ollama)
generator = ScenarioGenerator(model_name="qwen2.5:0.5b")
scenario = generator.generate_scenario(
    objective="privilege escalation",
    ttps=ttps[:20],
    num_steps=5
)
print(f"Generated: {scenario.name}")

# 3. 또는 Mock 모드
generator_mock = ScenarioGenerator(use_mock=True)
scenario_mock = generator_mock.generate_scenario(
    objective="data exfiltration",
    ttps=ttps[:20],
    num_steps=5
)
```

### Option 3: 특정 Tactic으로 필터링하여 생성

```python
from collector.attack_collector import AttackCollector
from generator.scenario_generator import ScenarioGenerator

# Collector 초기화
collector = AttackCollector(cache_dir="core-service/data/attack")
raw_data = collector.fetch_attack_data(source='local')
ttps = collector.parse_techniques(raw_data)

# 특정 Tactic만 필터링
persistence_ttps = collector.filter_by_tactic('persistence')
escalation_ttps = collector.filter_by_tactic('privilege-escalation')

# 조합하여 시나리오 생성
combined_ttps = persistence_ttps + escalation_ttps

generator = ScenarioGenerator(model_name="qwen2.5:0.5b")
scenario = generator.generate_scenario(
    objective="establish persistence and escalate privileges",
    ttps=combined_ttps[:20],
    num_steps=6
)
```

---

## 🔧 고급 설정

### Ollama 모델 변경

메모리가 충분하다면 더 좋은 모델을 사용할 수 있습니다:

```bash
# 1. 모델 다운로드
ollama pull llama3.2      # 2GB, 더 나은 품질
ollama pull mistral       # 7GB, 고품질
ollama pull qwen2.5:7b    # 7GB, 한국어 우수

# 2. 스크립트 실행 시 모델 이름 입력
python core-service/examples/run_generator.py
# Model name [default: qwen2.5:0.5b]: llama3.2
```

### 생성 파라미터 조정

`scenario_generator.py`의 `_generate_with_llm()` 메서드에서 조정 가능:

```python
response = client.chat(
    model=model_name,
    messages=[...],
    options={
        'temperature': 0.7,      # 창의성 (0.0 ~ 1.0)
        'top_p': 0.9,           # 샘플링 범위
        'num_predict': 1024,    # 최대 토큰 수
    }
)
```

- `temperature` ↑ = 더 창의적, 다양한 시나리오
- `temperature` ↓ = 더 일관적, 안정적인 시나리오

---

## 📊 출력 파일

### TTP Database (`ttp_database.json`)

```json
{
  "T1059.004": {
    "name": "Unix Shell",
    "tactics": ["execution"],
    "platforms": ["Linux", "macOS"],
    "description": "Adversaries may abuse Unix shell commands...",
    "data_sources": ["Process: Process Creation"],
    "detection": "Unix shell usage may be common..."
  },
  ...
}
```

### Scenario (`<objective>.json`)

```json
{
  "name": "Privilege Escalation Attack",
  "description": "Multi-stage attack to gain elevated privileges",
  "objective": "privilege escalation on Linux server",
  "steps": [
    {
      "stage": "execution",
      "ttp": "T1059.004",
      "description": "Execute malicious commands via Unix shell"
    },
    ...
  ]
}
```

---

## 🐛 트러블슈팅

### 문제 1: "ModuleNotFoundError: No module named 'collector'"

**원인:** Python 경로가 설정되지 않음

**해결:**
```bash
# 프로젝트 루트에서 실행
cd /data/cddpt/lab_project
python core-service/examples/run_collector.py
```

### 문제 2: "TTP database not found"

**원인:** Collector를 먼저 실행하지 않음

**해결:**
```bash
# Collector 먼저 실행
python core-service/examples/run_collector.py

# 그 다음 Generator 실행
python core-service/examples/run_generator.py
```

### 문제 3: "Ollama generation failed: memory error"

**원인:** 메모리 부족

**해결:**
```bash
# 더 작은 모델 사용
ollama pull qwen2.5:0.5b  # 397MB

# 또는 Mock 모드 사용
python core-service/examples/run_generator.py
# 모드 선택 시 "2" 입력 (Mock)
```

### 문제 4: "Could not connect to ollama server"

**원인:** Ollama 서비스가 실행되지 않음

**해결:**
```bash
# 서비스 시작
sudo systemctl start ollama

# 상태 확인
systemctl status ollama

# 또는 수동 실행
ollama serve &
```

---

## 📚 추가 리소스

- [Ollama 설치 가이드](../OLLAMA_SETUP.md)
- [아키텍처 설계 문서](../../../docs/plans/2026-02-06-attack-simulator-architecture-design.md)
- [검증 계획](~/.claude/plans/logical-baking-gem.md)

---

## 💡 팁

### 빠른 테스트

Mock 모드로 빠르게 기능 테스트:
```bash
python core-service/examples/run_pipeline.py
# Skip collector? y
# Use mock mode? y
```

### 배치 처리

여러 시나리오를 자동으로 생성하려면:
```python
objectives = [
    "ransomware attack",
    "data exfiltration",
    "privilege escalation",
    "lateral movement"
]

for objective in objectives:
    scenario = generator.generate_scenario(
        objective=objective,
        ttps=ttps[:20],
        num_steps=5
    )
    # 저장...
```

### 성능 최적화

1. **Collector**: 로컬 캐시 사용 (`source='local'`)
2. **Generator**: 작은 모델 사용 (`qwen2.5:0.5b`)
3. **TTP 개수 제한**: `ttps[:10]` (10개만 사용)
4. **단계 수 감소**: `num_steps=3` (3단계만 생성)
