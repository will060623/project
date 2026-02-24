## Context

NGNS 프로젝트의 "LLM 기반 사이버 공격 재현 시뮬레이터"에서 B파트(DSL/Playbook) 담당.
ATT&CK 메타데이터 + Atomic Red Team YAML을 결합하여 기법별 템플릿을 자동 생성하고 SQLite DB에 저장.
나중에 playbook 변환기가 이 DB에서 기법 템플릿을 조회하여 DSL과 매핑, 실행 가능한 playbook을 조립.

## 프로젝트 구조

`템플릿 자동 생성기/
├── main.py                    # CLI 진입점 (argparse)
├── config.py                  # 상수, 대상 기법 목록, 경로
├── requirements.txt           # pyyaml>=6.0.1 (나머지 stdlib)
├── data_sources/
│   ├── __init__.py
│   ├── attack_lookup.py       # DSL 변환기의 TechniqueLookup 재사용 래퍼
│   ├── atomic_fetcher.py      # Atomic Red Team YAML 다운로드/캐시
│   └── atomic_parser.py       # Atomic YAML 파싱
├── llm/
│   ├── __init__.py
│   ├── base.py                # 추상 LLM 인터페이스 (ABC)
│   └── noop_merger.py         # LLM 없이 직접 병합 모드 (기본)
├── generator/
│   ├── __init__.py
│   ├── template_builder.py    # 핵심: ATT&CK + Atomic + LLM → 템플릿
│   └── schema.py              # 템플릿 JSON 스키마 검증
├── storage/
│   ├── __init__.py
│   └── sqlite_store.py        # SQLite CRUD
└── atomic_cache/              # 다운로드된 Atomic YAML 캐시 (gitignore)`

## 템플릿 JSON 스키마

`{
  "schema_version": "1.0",
  "technique_id": "T1059.001",
  "technique_name": "Command and Scripting Interpreter: PowerShell",
  "tactic": { "id": "TA0002", "name": "Execution" },
  "platforms": ["Windows"],
  "description": "ATT&CK 원본 설명...",
  "atomic_tests": [
    {
      "test_name": "Mimikatz",
      "test_guid": "f3132740-...",
      "supported_platforms": ["windows"],
      "input_arguments": { "mimurl": { "description": "...", "type": "url", "default": "..." } },
      "executor": { "name": "powershell", "elevation_required": false, "command": "...", "cleanup_command": null },
      "dependencies": []
    }
  ],
  "execution_summary": {
    "executor_types": ["powershell"],
    "has_cleanup": true,
    "requires_elevation": false,
    "total_tests": 3,
    "argument_count": 2
  },
  "generated_at": "2026-02-10T15:00:00Z",
  "generation_mode": "direct_merge"
}`

## SQLite 스키마

`CREATE TABLE templates (
    technique_id    TEXT PRIMARY KEY,
    technique_name  TEXT NOT NULL,
    tactic_id       TEXT NOT NULL,
    tactic_name     TEXT NOT NULL,
    platforms       TEXT NOT NULL,        -- JSON array
    template_json   TEXT NOT NULL,        -- 전체 템플릿 JSON
    generation_mode TEXT DEFAULT 'direct_merge',
    atomic_test_count INTEGER DEFAULT 0,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);`

## 파이프라인 흐름

`각 technique_id에 대해:
1. ATT&CK 메타데이터 조회 (TechniqueLookup 재사용)
2. Atomic Red Team YAML 다운로드 (GitHub raw URL → atomic_cache/)
3. Atomic YAML 파싱 (atomic_tests 추출/정규화)
4. 병합 (ATT&CK + Atomic + execution_summary 계산)
5. 스키마 검증
6. SQLite DB 저장 (upsert)
7. 진행률 출력: [12/40] T1059.001 OK`

## Atomic Red Team 다운로드 전략

GitHub raw URL로 개별 파일 다운로드 (urllib.request, stdlib):

`https://raw.githubusercontent.com/redcanaryco/atomic-red-team/master/atomics/{TID}/{TID}.yaml`

- 40개 파일만 다운로드 (각 5~50KB)
- atomic_cache/ 디렉토리에 캐시
- -no-cache 플래그로 재다운로드

## 대상 기법 40개

| Tactic | Techniques |
| --- | --- |
| Initial Access | T1566.001, T1190, T1078 |
| Execution | T1059.001, T1059.003, T1204.002, T1047 |
| Persistence | T1547.001, T1053.005, T1136.001, T1543.003 |
| Privilege Escalation | T1548.002, T1134.001, T1055 |
| Defense Evasion | T1562.001, T1070.004, T1027, T1218.011, T1036.005 |
| Credential Access | T1003.001, T1003.003, T1110.001, T1552.001 |
| Discovery | T1082, T1083, T1018, T1016, T1057 |
| Lateral Movement | T1021.001, T1021.002, T1570 |
| Collection | T1113, T1005, T1560.001 |
| C2 | T1071.001, T1105, T1572 |
| Exfiltration | T1041, T1048.003 |
| Impact | T1486, T1489 |

## 재사용할 기존 코드

- `DSL_변환기_데모/data/technique_lookup.py` → TechniqueLookup 클래스 (sys.path로 import)
- `DSL_변환기_데모/data/enterprise_technique_lookup.json` → ATT&CK 데이터
- converter.py의 argparse 패턴 → CLI 구조 참고

## 구현 순서

1. config.py (상수, 기법 목록)
2. data_sources/attack_lookup.py (TechniqueLookup 래퍼)
3. data_sources/atomic_fetcher.py (HTTP 다운로드 + 캐시)
4. data_sources/atomic_parser.py (YAML 파싱)
5. storage/sqlite_store.py (DB 초기화 + upsert + 조회)
6. generator/schema.py (검증)
7. llm/base.py + llm/noop_merger.py (추상 인터페이스 + 직접 병합)
8. generator/template_builder.py (파이프라인 오케스트레이션)
9. main.py (CLI)
10. requirements.txt

## CLI 사용법

`python main.py generate              # 40개 전체 생성
python main.py generate T1059.001    # 단일 기법 생성
python main.py list                  # 저장된 템플릿 목록
python main.py export T1059.001      # 템플릿 JSON 출력
python main.py stats                 # DB 통계
python main.py --no-cache generate   # 캐시 무시하고 재다운로드`

## 검증 방법

1. `python main.py generate T1059.001` 실행 → 단일 기법 생성 성공 확인
2. `python main.py export T1059.001` → JSON 출력 검증 (스키마 일치)
3. `python main.py generate` → 40개 전체 생성, 성공/실패 통계 확인
4. `python main.py list` → DB에 저장된 템플릿 목록 확인
5. `python main.py stats` → 총 템플릿 수, tactic별 분포 확인

User approved the plan