# 팀 개발 환경 표준화 가이드

> **작성자**: 최동진 (프로젝트 리더)
> **작성일**: 2026-02-24
> **대상**: 김가경 (A — Collector/Generator), 김민석 (B — Converter/Playbook)
> **상태**: **v1.0 — 팀 전원 필수 준수**

---

## 목차

1. [프로젝트 현황](#1-프로젝트-현황)
2. [환경 설정 (최초 1회)](#2-환경-설정-최초-1회)
3. [코딩 규칙](#3-코딩-규칙)
4. [Git 운영 규칙](#4-git-운영-규칙)
5. [서비스 간 인터페이스 계약](#5-서비스-간-인터페이스-계약)
6. [역할별 체크리스트](#6-역할별-체크리스트)
7. [통합 일정](#7-통합-일정)
8. [FAQ](#8-faq)

---

## 1. 프로젝트 현황

### 1.1 전체 아키텍처

```
[사용자 입력: 공격 목표]
       ↓
  Core Service (Flask, :5000)
  ├── Collector (A) — ATT&CK TTP 수집·구조화
  ├── Generator (A) — LLM으로 공격 시나리오 생성
  └── Converter (B) — 시나리오 → 실행 가능한 Playbook YAML 변환
       ↓ HTTP POST /api/execute
  Execution Service (FastAPI, :5001) — 최동진
  ├── Orchestrator — Docker/VM 자동 선택 + 실행 흐름 관리
  ├── Docker Executor — 컨테이너 기반 공격 실행
  ├── VM Executor — QEMU/KVM 기반 실행 (Phase B)
  └── Safety Guard — 위험 명령 차단
       ↓
  Dashboard (Flask, :8080) — 공동
```

### 1.2 현재 진행 상황

| 서비스 | 담당 | 상태 | 비고 |
|--------|------|------|------|
| Execution Service | 최동진 | **Phase A 완료** | Docker Executor, Safety Guard, Orchestrator, API 서버 동작 중 |
| Core Service — Collector | 김가경 | 개발 중 | ATT&CK 파서 |
| Core Service — Generator | 김가경 | 개발 중 | LLM 연동 |
| Core Service — Converter | 김민석 | 계획 중 | DSL/Playbook 변환 |
| Dashboard | 공동 | 미시작 | Week 10 이후 |

### 1.3 디렉토리 구조

```
attack-simulator/
├── pyproject.toml              ← 프로젝트 설정 (린트/포맷/테스트)
├── Makefile                    ← 팀 공용 명령어
├── docker-compose.yml          ← 전체 서비스 통합 실행
├── .editorconfig               ← 에디터 기본 설정
├── .pre-commit-config.yaml     ← 커밋 전 자동 검사
├── .env.example                ← 환경 변수 템플릿
├── .gitignore
│
├── core-service/               ← 김가경, 김민석
│   ├── requirements.txt
│   ├── src/
│   │   ├── collector/          ← A: ATT&CK 데이터 수집
│   │   ├── generator/          ← A: LLM 시나리오 생성
│   │   └── converter/          ← B: Playbook 변환 (신규 생성 필요)
│   └── tests/
│
├── execution-service/          ← 최동진
│   ├── requirements.txt
│   ├── src/
│   │   ├── api/                ← FastAPI 서버
│   │   ├── orchestrator/       ← 실행 관리
│   │   ├── docker_executor/    ← Docker 실행
│   │   ├── vm_executor/        ← VM 실행
│   │   └── common/             ← Safety Guard, 설정
│   ├── docker/                 ← 공격 환경 (attacker/victim)
│   └── tests/
│
├── shared/                     ← 공용 데이터 모델 (전원 사용)
│   ├── models.py               ← Pydantic 모델 + dataclass
│   ├── exceptions.py           ← 예외 계층
│   └── utils.py
│
├── dashboard/                  ← 공동
│   └── requirements.txt
│
└── docs/                       ← 문서
    ├── team-environment-guide.md       ← 이 문서
    ├── core-service-requirements.md    ← Core팀 요구사항
    ├── core-service-integration-guide.md ← 통합 가이드 (API 상세)
    ├── playbook-variable-guide.md      ← 템플릿 변수 가이드
    └── git-branching-guide.md          ← Git 운영
```

---

## 2. 환경 설정 (최초 1회)

### 2.1 필수 환경

| 항목 | 요구 사항 |
|------|-----------|
| OS | WSL2 Ubuntu 22.04 (Windows) 또는 Ubuntu 22.04+ |
| Python | **3.10 이상, 3.13 미만** (`python3 --version`으로 확인) |
| Git | 2.34+ |
| Docker | `docker.io` + `docker compose` (Execution Service 테스트 시) |

### 2.2 초기 설정 명령어

```bash
# 1) 저장소 클론 (이미 했으면 스킵)
git clone <repo-url>
cd attack-simulator

# 2) develop 브랜치로 이동
git checkout develop
git pull origin develop

# 3) 의존성 설치 (역할별)
make setup-core     # A, B 팀원 (Core Service)
# 또는
make setup-exec     # C 팀원 (Execution Service)
# 또는
make setup          # 전체 설치

# 4) 환경 변수 설정
cp .env.example .env
# .env 파일을 열고 필요한 값 수정 (LLM API 키 등)

# 5) 설정 확인
make lint           # 린트 검사 — 에러 없어야 함
make test-core      # Core 테스트 — 패스해야 함
```

### 2.3 VS Code 권장 확장

```
EditorConfig for VS Code    — .editorconfig 자동 적용
Python (Microsoft)          — Python 지원
Ruff (Astral)               — 린트/포맷 통합
YAML (Red Hat)              — YAML 지원
GitLens                     — Git 이력 시각화
```

VS Code 설정 (`settings.json`):
```json
{
  "[python]": {
    "editor.formatOnSave": true,
    "editor.defaultFormatter": "charliermarsh.ruff",
    "editor.codeActionsOnSave": {
      "source.fixAll.ruff": "explicit",
      "source.organizeImports.ruff": "explicit"
    }
  }
}
```

---

## 3. 코딩 규칙

### 3.1 자동 적용 (도구가 강제)

| 항목 | 도구 | 설정 위치 |
|------|------|-----------|
| 코드 포매팅 | `ruff format` | pyproject.toml |
| Import 정렬 | `ruff check --select I` | pyproject.toml |
| 린트 검사 | `ruff check` | pyproject.toml |
| 커밋 전 자동 검사 | `pre-commit` | .pre-commit-config.yaml |

**포매팅/린트는 pre-commit hook이 자동으로 처리합니다.** 커밋할 때 규칙 위반이 있으면 자동 수정되거나 커밋이 차단됩니다.

수동 실행:
```bash
make format     # 전체 코드 자동 포매팅
make lint       # 전체 코드 린트 검사
```

### 3.2 수동 준수 (개발자가 지킴)

| 규칙 | 설명 |
|------|------|
| **Type hints 필수** | 함수 인자와 반환 타입을 명시 (`def foo(x: int) -> str:`) |
| **Docstring: Google 스타일** | 모든 public 함수에 docstring 작성 |
| **로깅: structlog** | `print()` 대신 `structlog.get_logger()` 사용 |
| **예외: shared/exceptions.py** | 커스텀 예외는 반드시 `SimulatorException` 계층 사용 |
| **모델: shared/models.py** | 서비스 간 주고받는 데이터는 반드시 `shared/models.py` 정의 사용 |
| **라인 길이 100자** | 포매터가 자동 처리하지만, 의식적으로 짧게 작성 |

### 3.3 Docstring 예시 (Google 스타일)

```python
def generate_scenario(objective: str, ttps: list[TTP]) -> Scenario:
    """공격 시나리오를 생성한다.

    Args:
        objective: 공격 목표 설명 (예: "웹 서버 침투 후 데이터 유출")
        ttps: 사용할 ATT&CK TTP 목록

    Returns:
        생성된 공격 시나리오

    Raises:
        GenerationError: LLM 호출 실패 시
    """
```

---

## 4. Git 운영 규칙

> 상세: `docs/git-branching-guide.md` 참고

### 4.1 브랜치 구조

```
main          ← 안정 릴리스 (직접 push 금지, PR only)
 └── develop  ← 개발 통합 (일상 작업 base)
      ├── feature/collector-stix-parser    ← A: 기능 개발
      ├── feature/playbook-converter       ← B: 기능 개발
      └── feature/vm-executor              ← C: 기능 개발
```

### 4.2 작업 흐름

```bash
# 1) develop 최신화
git checkout develop && git pull origin develop

# 2) feature 브랜치 생성
git checkout -b feature/기능이름

# 3) 작업 + 커밋
git add 파일명
git commit -m "feat: 설명"
# → pre-commit hook이 자동으로 ruff format + lint 실행

# 4) develop에 merge
git checkout develop && git pull origin develop
git merge feature/기능이름
git push origin develop
```

### 4.3 커밋 메시지 규칙

```
<type>: <설명 (한글 OK)>

type:
  feat:     새 기능
  fix:      버그 수정
  docs:     문서 변경
  test:     테스트 추가/수정
  refactor: 리팩토링
  chore:    빌드, 설정 등 기타
```

### 4.4 금지 사항

- `main`에 직접 push **금지** (pre-commit hook이 차단)
- `.env`, API 키, 자격 증명 파일 커밋 **금지**
- `shared/models.py` 또는 `shared/exceptions.py` 수정 시 **반드시 팀 전원 논의 후** 진행

---

## 5. 서비스 간 인터페이스 계약

### 5.1 데이터 흐름

```
A: Collector                  B: Converter                    C: Execution
─────────────────────────────────────────────────────────────────────────
ATT&CK JSON → TTP 목록   →   TTP + LLM 시나리오 → Playbook YAML   →   실행 + 결과 반환
                              (shared/models.py의 형식 준수)
```

### 5.2 공유 모델 (shared/models.py) — 절대 규약

**Core Service (A) 출력:**

```python
# A가 생성하는 데이터
@dataclass
class TTP:
    technique_id: str      # "T1190"
    name: str              # "Exploit Public-Facing Application"
    tactics: List[str]     # ["initial-access"]
    platforms: List[str]   # ["Linux"]
    description: str

@dataclass
class AttackStep:
    stage: str             # "정찰", "초기접근", "권한상승" 등
    ttp_id: str            # "T1190"
    description: str       # "웹 서버의 CGI 취약점을 이용하여 접근"

@dataclass
class Scenario:
    name: str
    description: str
    objective: str
    steps: List[AttackStep]
```

**Core Service (B) 출력 → Execution Service 입력:**

```python
# B가 변환하여 Execution Service에 보내는 데이터
class TestStep(BaseModel):
    technique: str                    # 필수: "T1190"
    executor: str = "bash"            # 선택: 기본 "bash"
    command: str                      # 필수: "curl -s 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=id'"
    target: Literal["victim", "attacker"] = "victim"  # 필수: 실행 대상
    execution_mode: Optional[ExecutionMode] = None     # 선택: 미지정 시 자동선택
    expected_output: Optional[str] = None              # 권장: 정규식 패턴

class Playbook(BaseModel):
    scenario: str                     # 필수: 시나리오 이름
    tests: list[TestStep]             # 필수: 1~100개 공격 단계
    variables: dict[str, str] = {}    # 선택: 기본 환경변수 덮어쓰기
```

### 5.3 API 계약 — Execution Service 엔드포인트

| Method | Endpoint | 요청 | 응답 |
|--------|----------|------|------|
| `POST` | `/api/execute` | `ExecuteRequest` JSON | `ExecutionResult` JSON |
| `GET` | `/api/status/{exec_id}` | — | `ExecutionResult` JSON |
| `GET` | `/health` | — | `{"status": "ok"}` |

**요청 예시:**
```json
{
  "playbook": {
    "scenario": "웹 서버 침투",
    "tests": [
      {
        "technique": "T1190",
        "command": "curl -s 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=id'",
        "target": "attacker",
        "expected_output": "uid="
      }
    ]
  }
}
```

**응답 예시:**
```json
{
  "exec_id": "a1b2c3d4",
  "scenario": "웹 서버 침투",
  "status": "success",
  "steps": [
    {
      "technique": "T1190",
      "command": "curl -s 'http://10.10.0.3/cgi-bin/cmd.sh?cmd=id'",
      "execution_mode": "docker",
      "status": "success",
      "output": "uid=33(www-data)",
      "duration_seconds": 0.85
    }
  ],
  "total_duration_seconds": 0.85
}
```

> 상세 API 문서: `docs/core-service-integration-guide.md`
> 템플릿 변수 가이드: `docs/playbook-variable-guide.md`

### 5.4 템플릿 변수 (IP 하드코딩 절대 금지)

Playbook의 `command`에서 사용할 변수 목록:

| 변수 | 기본값 | 용도 |
|------|--------|------|
| `{{VICTIM_IP}}` | 10.10.0.3 | 피해자 IP |
| `{{ATTACKER_IP}}` | 10.10.0.2 | 공격자 IP |
| `{{VICTIM_USER}}` | victim | SSH 사용자명 |
| `{{VICTIM_PASSWORD}}` | password123 | SSH 비밀번호 |
| `{{ROOT_PASSWORD}}` | toor | root 비밀번호 |
| `{{SUBNET}}` | 10.10.0.0/24 | 내부 네트워크 |
| `{{LOOT_DIR}}` | /tmp/loot | 수집 경로 |
| `{{SSH_PORT}}` | 22 | SSH 포트 |
| `{{HTTP_PORT}}` | 80 | HTTP 포트 |
| `{{FTP_PORT}}` | 21 | FTP 포트 |
| `{{ATTACKER_HTTP_PORT}}` | 8080 | C2 수신 서버 포트 |

Execution Service의 Orchestrator가 실행 전에 이 변수들을 실제 값으로 치환합니다.

### 5.5 Playbook 유효성 검증 (B의 책임)

```python
from shared.models import Playbook

def validate_playbook(data: dict) -> Playbook:
    """Playbook 데이터를 검증한다.

    Args:
        data: LLM이 생성한 Playbook dict

    Returns:
        검증된 Playbook 객체

    Raises:
        pydantic.ValidationError: 필수 필드 누락 또는 타입 불일치
    """
    return Playbook(**data)
```

이 검증을 Execution Service에 보내기 전에 반드시 수행해야 합니다.

---

## 6. 역할별 체크리스트

### 6.1 A (김가경) — Collector + Generator

**만드는 것:**
- `core-service/src/collector/attack_collector.py` — ATT&CK STIX JSON → `TTP` 리스트
- `core-service/src/generator/scenario_generator.py` — TTP 리스트 + 목표 → `Scenario` 객체

**지켜야 할 것:**
- [ ] `shared/models.py`의 `TTP`, `AttackStep`, `Scenario` 모델 그대로 사용
- [ ] `shared/exceptions.py`의 `CollectorError`, `GenerationError` 예외 사용
- [ ] LLM 프롬프트에 템플릿 변수 목록 포함 (섹션 5.4)
- [ ] LLM 프롬프트에 Playbook YAML 출력 형식 포함 (아래 참고)
- [ ] `make lint` 통과
- [ ] 유닛 테스트 작성 (`core-service/tests/unit/`)

**LLM이 알아야 할 것 (프롬프트에 넣어주세요):**
```
1. IP 하드코딩 금지 — {{VICTIM_IP}} 등 템플릿 사용
2. 외부 URL 사용 금지 — 격리 네트워크, 인터넷 없음
3. "systemctl" 대신 "service" 사용 — Docker에 systemd 없음
4. 실패를 숨기지 않기 — "|| echo" 패턴 금지
5. 멱등한 명령어 작성 — 여러 번 실행해도 안전하게
```

### 6.2 B (김민석) — Converter

**만드는 것:**
- `core-service/src/converter/playbook_converter.py` — `Scenario` → Execution Service API 요청 JSON

**두 가지 방법 중 택 1:**

| 방법 | 설명 | 장점 | 단점 |
|------|------|------|------|
| **방법 A (권장)** | LLM이 직접 Playbook YAML 생성 | 단순, LLM 호출 1회 | LLM 프롬프트 수정 필요 |
| **방법 B** | Scenario → Converter → Playbook | 기존 코드 유지 | LLM 호출 2회, 복잡 |

**방법 A 선택 시 B가 할 일:**
1. LLM 출력 YAML 파서 구현 → `Playbook` dict로 변환
2. `shared.models.Playbook(**data)` 검증
3. `requests.post("http://localhost:5001/api/execute", json=request_data)` 호출 코드

**방법 B 선택 시 B가 할 일:**
1. `PlaybookConverter` 클래스 구현 — AttackStep.description → command 변환
2. LLM 2차 호출로 실행 가능한 명령어 생성
3. 검증 + API 호출

**지켜야 할 것:**
- [ ] 출력이 `shared/models.py`의 `Playbook`, `TestStep` 형식을 100% 준수
- [ ] `Playbook(**data)` 검증을 API 호출 전에 반드시 수행
- [ ] `command` 필드에 실행 가능한 bash 명령어 포함 (설명 아님)
- [ ] IP 하드코딩 대신 `{{VICTIM_IP}}` 등 템플릿 변수 사용
- [ ] `make lint` 통과
- [ ] 유닛 테스트 작성

### 6.3 C (최동진) — Execution Service

- Execution Service API 안정 유지
- A, B 팀원의 질문에 응답
- 통합 테스트 시 인터페이스 조정

---

## 7. 통합 일정

```
현재 (Week 4)
  │
  ├── Week 5-7: 각자 독립 개발
  │     A: Generator 완성
  │     B: Converter 프로토타입
  │     C: VM Executor
  │
  ├── Week 8 (3/23) ★ 1차 통합 마일스톤
  │     목표: 간단한 시나리오 1개 E2E 동작
  │     A+B: LLM → Playbook YAML → Execution Service 호출
  │     C: API 안정화
  │
  ├── Week 10-12: 기능 보강 + Dashboard
  │
  ├── Week 13 (4/27) ★ 2차 통합 마일스톤
  │     목표: 전체 파이프라인 E2E
  │
  └── Week 16 (5/18): 최종 데모 + 보고서
```

### 1차 통합 (Week 8) 준비 체크리스트

- [ ] A: LLM이 Playbook YAML 형식으로 출력
- [ ] B: Playbook 검증 + Execution Service API 호출 코드 동작
- [ ] C: `POST /api/execute` 정상 응답
- [ ] 전원: `make check` 통과 (포맷 + 린트 + 유닛 테스트)

---

## 8. FAQ

### Q: shared/models.py를 수정하고 싶은데요?
**A:** 팀 전원에게 알리고 develop 브랜치에서 PR로 논의하세요. shared 디렉토리는 모든 서비스가 의존하므로 단독 수정 금지입니다.

### Q: 새로운 Python 패키지를 추가하고 싶어요
**A:** 본인 서비스의 `requirements.txt`에 **버전 고정**해서 추가하세요. (`package==1.2.3`) 공통 패키지는 논의 후 추가합니다.

### Q: Docker가 필요한가요?
**A:** A, B 팀원은 Core Service 개발 단계에서는 Docker 없이도 작업 가능합니다. 통합 테스트(Week 8~) 시점부터 Docker가 필요합니다.

### Q: LLM 모델은 뭘 써야 하나요?
**A:** A 팀원이 결정합니다. 로컬 모델(transformers)이든 API(OpenAI)든 상관없습니다. 중요한 건 **출력 형식**(Playbook YAML)을 맞추는 것입니다.

### Q: Execution Service를 직접 테스트하고 싶어요
**A:** Docker 환경이 필요합니다:
```bash
sudo service docker start              # WSL에서 Docker 데몬 시작
make docker-build && make docker-up     # 공격 환경 시작
make run-exec                           # Execution Service 시작
# 브라우저에서 http://localhost:5001/docs 접속 → Swagger UI
```

### Q: pre-commit이 커밋을 거부해요
**A:** `make format`을 실행한 후 다시 `git add` + `git commit` 하세요. 대부분 자동 수정됩니다.

---

## 참고 문서

| 문서 | 내용 |
|------|------|
| `docs/core-service-requirements.md` | Execution Service가 Core Service에 요구하는 3가지 사항 |
| `docs/core-service-integration-guide.md` | API 상세 사용법 + 코드 예제 + FAQ |
| `docs/playbook-variable-guide.md` | 템플릿 변수 전체 목록 + 작성 규칙 |
| `docs/git-branching-guide.md` | Git 브랜치 운영 상세 |

---

**질문이 있으면 최동진에게 연락하세요.**
