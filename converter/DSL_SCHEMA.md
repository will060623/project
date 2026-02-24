# Converter DSL Schema 명세서

> Version: `scenario-dsl/1.1`
> 환경: Docker Ubuntu (attacker / victim 컨테이너)
> 최종 수정: 2026-02-23

---

## 전체 파이프라인

```
입력 파일 (.txt / .json / .yaml)
    │
    ▼  [DSL 변환기 — LLM 파싱]
① 시나리오 DSL  (*_dsl.yaml)          ← 공격 시나리오 구조 정의
    │
    │  [playbook 변환기 — template_mapper]
    │◄──────── ② 템플릿 DSL (templates.db)  ← 기법별 실행 방법 정의
    │
    ▼  [playbook 변환기 — YamlPlaybookExporter]
③ 출력 playbook DSL  (*_playbook.yaml) ← Execution Service 지시문
```

---

## ① 시나리오 DSL — `scenario-dsl/1.1`

**생성**: DSL 변환기 (`DSL_변환기_데모/exporter/yaml_exporter.py`)
**소비**: playbook 변환기 (`playbook_변환기/converter/dsl_loader.py`)
**파일 위치**: `converter/output/*_dsl.yaml`

### 스키마

```yaml
# ─── 최상위 ───────────────────────────────────────────────────────────────────
dsl_version: "scenario-dsl/1.1"      # [필수] DSL 버전 식별자

scenario:
  id: "scn-<slug>"                    # [필수] 시나리오 고유 ID (파일명 기반 자동 생성)
  name: "시나리오 이름"               # [필수] 시나리오 표시 이름
  objective:                          # [필수] 목표 목록 (LLM description에서 추출)
    - "첫 번째 목표"
    - "두 번째 목표"
  scope:
    environment: "docker"             # [고정] 실행 환경
    sandbox_only: true                # [고정] 실제 인프라 사용 금지
  severity: "high"                    # [선택] critical / high / medium / low
  scenario_type: "linear"             # [선택] linear / branching
  safety_default: "risky"             # [선택] 미지정 step의 기본 안전등급

assets:                               # [고정] 환경 역할 선언
  victim:
    kind: container
    selector: victim
  attacker:
    kind: container
    selector: attacker

# ─── 공격 단계 ────────────────────────────────────────────────────────────────
attack_chain:
  - id: "step-01"                     # [필수] 단계 고유 ID (step-NN 형식)
    step: 1                           # [필수] 순서 번호 (정수)
    name: "Initial Access"            # [필수] 전술(Tactic) 이름
    tactic: "TA0001"                  # [필수] MITRE ATT&CK 전술 ID
    technique:
      id: "T1190"                     # [필수] MITRE ATT&CK 기법 ID (Txxxx 또는 Txxxx.xxx)
      name: "Exploit Public-Facing Application"  # [필수] 기법 이름
    description: "단계 설명"          # [선택] 자유 텍스트 설명
    target: "attacker"                # [필수] victim | attacker  (자동 추론)
    inputs:                           # [선택] 템플릿에 주입할 파라미터
      url: "http://192.168.1.100/admin"
      method: "POST"
    template_ref: ~                   # [선택] "atomic:T1190#linux" 형식 힌트 (LLM 담당)
    depends_on: []                    # [선택] 선행 step ID 목록 (LLM 담당)
    control:
      safety: "risky"                 # [필수] harmless | risky | destructive (자동 추론)
      on_fail: "stop"                 # [필수] stop | continue | skip (자동 추론)
      timeout_sec: 30                 # [필수] 실행 제한 시간 (초)
```

### 자동 추론 규칙

#### `target` 추론 (기법 ID 우선, tactic fallback)

| target | 해당 기법/전술 |
|--------|---------------|
| `attacker` | T1190, T1566.x, T1105, T1110.x, T1071.x (공격자 머신에서 실행) |
| `victim` | T1082, T1016, T1018, T1057 등 discovery / persistence / credential access (피해자 머신에서 실행) |

#### `safety` 추론

| safety | 해당 기법 |
|--------|---------|
| `harmless` | T1082, T1016, T1018, T1057, T1083, T1087, T1049, T1033, T1007, T1046, T1069, T1552.001 등 (읽기 전용) |
| `destructive` | T1070.x (파일 삭제), T1486 (랜섬웨어), T1485 (데이터 파괴), T1562.x (보안 도구 비활성화) |
| `risky` | 위 외 나머지 전부 (기본값) |

#### `on_fail` 추론

| on_fail | 조건 |
|---------|------|
| `stop` | Initial Access 전술 (TA0001) — 침투 실패 시 후속 단계 의미 없음 |
| `continue` | 나머지 전부 (기본값) |

### 실제 예시

```yaml
dsl_version: scenario-dsl/1.1
scenario:
  id: scn-리눅스-웹-서버-침투-및-데이터-유출
  name: 리눅스 웹 서버 침투 및 데이터 유출
  objective:
    - 외부 공격자가 인터넷에 노출된 리눅스 웹 서버를 대상으로 초기 침투 후 내부 정찰, 자격증명 탈취, 지속성 확보, 데이터 수집 및 유출까지 전 과정을 재현
  scope:
    environment: docker
    sandbox_only: true
  severity: high
  scenario_type: linear
  safety_default: risky
assets:
  victim:   {kind: container, selector: victim}
  attacker: {kind: container, selector: attacker}
attack_chain:
  - id: step-01
    step: 1
    name: Initial Access
    tactic: TA0001
    technique: {id: T1190, name: Exploit Public-Facing Application}
    target: attacker
    inputs: {url: "http://192.168.1.100/admin", method: POST}
    template_ref: ~
    depends_on: []
    control: {safety: risky, on_fail: stop, timeout_sec: 30}

  - id: step-02
    step: 2
    name: Discovery
    tactic: TA0007
    technique: {id: T1082, name: System Information Discovery}
    target: victim
    inputs: {}
    template_ref: ~
    depends_on: []
    control: {safety: harmless, on_fail: continue, timeout_sec: 30}
```

---

## ② 템플릿 DSL — Atomic Red Team Format

**생성**: templates_generater (`templates_generater/main.py generate`)
**소비**: playbook 변환기 (`playbook_변환기/converter/template_mapper.py`)
**저장**: `templates_generater/templates.db` (SQLite, `templates` 테이블)
**포맷**: Atomic Red Team 공식 포맷 기반, 커스텀 요약 필드 추가

> ⚠️ 이 DSL은 직접 편집하지 않습니다.
> `python templates_generater/main.py generate`로 자동 생성합니다.
> Atomic Red Team YAML에서 직접 변환됩니다.

### 스키마

```json
{
  "schema_version": "1.0",
  "technique_id": "T1082",
  "technique_name": "System Information Discovery",
  "tactic": {
    "id": "TA0007",
    "name": "Discovery"
  },
  "platforms": ["Linux", "Windows", "macOS"],
  "description": "기법 설명 (ATT&CK 원문)",
  "atomic_tests": [
    {
      "test_name": "List OS Information",
      "test_guid": "cccb070c-df86-4216-a5bc-9fb60c74e27c",
      "supported_platforms": ["linux", "macos"],
      "input_arguments": {
        "output_file": {
          "description": "Output file used to store the results.",
          "type": "path",
          "default": "/tmp/T1082.txt"
        }
      },
      "executor": {
        "name": "sh",
        "elevation_required": false,
        "command": "uname -a >> #{output_file}\nif [ -f /etc/os-release ]; then cat /etc/os-release >> #{output_file}; fi\n",
        "cleanup_command": "rm #{output_file} 2>/dev/null\n"
      },
      "dependencies": []
    }
  ],
  "execution_summary": {
    "executor_types": ["bash", "sh", "command_prompt", "powershell"],
    "has_cleanup": true,
    "requires_elevation": false,
    "total_tests": 40,
    "argument_count": 14
  },
  "generated_at": "2026-02-21T21:37:05Z",
  "generation_mode": "direct_merge"
}
```

### 주요 필드 설명

| 필드 | 설명 |
|------|------|
| `technique_id` | MITRE ATT&CK 기법 ID (PK) |
| `atomic_tests[].supported_platforms` | `linux` / `windows` / `macos` — 플랫폼 필터링 기준 |
| `atomic_tests[].executor.command` | 실행 명령어, `#{param}` 형식 플레이스홀더 포함 가능 |
| `atomic_tests[].input_arguments` | `#{param}` 기본값 정의 |
| `execution_summary` | 빠른 탐색용 요약 메타데이터 |

### 템플릿 조회 우선순위 (template_mapper.py)

```
1. technique_id로 DB 조회
2. atomic_tests 중 supported_platforms에 linux 포함 AND command 있는 것 선택
3. 없으면 플랫폼 무관하게 command 있는 첫 번째 테스트 선택
4. 없으면 → [MANUAL] 처리
```

---

## ③ 출력 playbook DSL — Execution Service 스키마

**생성**: playbook 변환기 (`playbook_변환기/exporters/yaml_exporter.py`)
**소비**: Execution Service
**파일 위치**: `converter/output/*_playbook.yaml`

### 스키마

```yaml
# ─── 최상위 ───────────────────────────────────────────────────────────────────
dsl_version: "scenario-dsl/1.1"      # [필수] 버전 추적용
scenario: "시나리오 이름"            # [필수] 시나리오 이름 (단순 문자열)

# ─── 실행 단계 목록 ───────────────────────────────────────────────────────────
tests:
  - step_id: "step-01"               # [필수] 시나리오 DSL step.id와 연결
    technique: "T1190"               # [필수] MITRE ATT&CK 기법 ID
    command: "curl -sk ..."          # [필수] 실행할 bash 명령어 (한 줄)
    executor: "bash"                 # [고정] bash (Docker Ubuntu 환경)
    target: "attacker"               # [필수] victim | attacker
    execution_mode: "docker"         # [고정] docker
    safety: "risky"                  # [필수] harmless | risky | destructive
    on_fail: "stop"                  # [필수] stop | continue | skip
    timeout_sec: 30                  # [필수] 실행 제한 시간 (초)
    depends_on: []                   # [필수] 선행 step_id 목록 (빈 배열이면 의존 없음)
```

### 명령어 결정 로직 (우선순위)

```
1. 템플릿 DB에서 linux 플랫폼 atomic test 발견
        → test.executor.command 사용 (#{param} 치환 후)

2. Windows 명령어 감지 (PowerShell / REG / %ENV% 등)
        → _LINUX_EQUIV_MAP에서 Linux 등가 명령어로 대체

3. 템플릿 없음 (MANUAL) + _LINUX_EQUIV_MAP에 등재
        → Linux 등가 명령어 사용

4. 위 모두 해당 없음
        → echo '[MANUAL] T1xxx'  또는  echo '[WINDOWS-ONLY] T1xxx'
```

### 실제 예시

```yaml
dsl_version: scenario-dsl/1.1
scenario: 리눅스 웹 서버 침투 및 데이터 유출
tests:
  - step_id: step-01
    technique: T1190
    command: curl -sk -X POST http://192.168.1.100/admin -d 'cmd=id' | head -5
    executor: bash
    target: attacker
    execution_mode: docker
    safety: risky
    on_fail: stop
    timeout_sec: 30
    depends_on: []

  - step_id: step-02
    technique: T1082
    command: uname -a >> /tmp/T1082.txt && if [ -f /etc/os-release ]; then cat /etc/os-release >> /tmp/T1082.txt; fi && cat /tmp/T1082.txt 2>/dev/null
    executor: bash
    target: victim
    execution_mode: docker
    safety: harmless
    on_fail: continue
    timeout_sec: 30
    depends_on: []

  - step_id: step-07
    technique: T1562.001
    command: systemctl stop rsyslog ; systemctl disable rsyslog
    executor: bash
    target: victim
    execution_mode: docker
    safety: destructive
    on_fail: continue
    timeout_sec: 30
    depends_on: []
```

---

## 필드 값 열거형 요약

| 필드 | 허용값 | 비고 |
|------|--------|------|
| `dsl_version` | `scenario-dsl/1.1` | 고정 |
| `target` | `victim` \| `attacker` | |
| `execution_mode` | `docker` | 현재 고정 |
| `executor` | `bash` | 현재 고정 |
| `safety` | `harmless` \| `risky` \| `destructive` | |
| `on_fail` | `stop` \| `continue` \| `skip` | |
| `timeout_sec` | 정수 (초) | 기본값 30 |
| `severity` | `critical` \| `high` \| `medium` \| `low` | 시나리오 DSL만 |
| `scenario_type` | `linear` \| `branching` | 시나리오 DSL만 |

---

## 현재 미구현 (v2 예정)

| 필드 | 위치 | 설명 |
|------|------|------|
| `template_ref` | 시나리오 DSL | `"atomic:T1082#linux"` 형식, LLM 담당자 작성 예정 |
| `depends_on` | 시나리오 DSL | 선행 단계 선언, LLM 담당자 작성 예정 |
| `success_criteria` | 시나리오 DSL | 성공 판정 기준 (파일 존재, exit code 등) |
| `artifacts` | 시나리오 DSL | 단계별 산출물 선언 (수집·검증 연계) |
| `observables` | 시나리오 DSL | 탐지 엔지니어링용 관측치 정의 |

---

## 관련 파일 경로

```
converter/
├── scenarios/                          # 입력 시나리오 파일 (.txt / .json / .yaml)
├── output/                             # 변환 결과물
│   ├── *_dsl.yaml                      # ① 시나리오 DSL
│   └── *_playbook.yaml                 # ③ 출력 playbook DSL
├── convert.py                          # 통합 실행 진입점
├── DSL_변환기_데모/
│   └── exporter/yaml_exporter.py       # ① 시나리오 DSL 생성
├── playbook_변환기/
│   ├── converter/dsl_loader.py         # ① 로딩 및 정규화
│   ├── converter/template_mapper.py    # ② 템플릿 DB 조회 및 매핑
│   ├── converter/playbook_assembler.py # Playbook IR 조립
│   └── exporters/yaml_exporter.py      # ③ 출력 playbook DSL 생성
└── templates_generater/
    ├── main.py                         # ② 템플릿 DB 생성 (generate 서브커맨드)
    └── templates.db                    # ② 템플릿 DSL 저장소 (SQLite)
```

## 변환 실행 방법

```bash
# 전체 scenarios/ 폴더 변환
python convert.py

# 단일 파일 변환
python convert.py linux_server_attack.txt --format yaml

# 템플릿 DB 재생성 (ATT&CK 데이터 업데이트 시)
python templates_generater/main.py generate
```
