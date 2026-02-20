# 학술자료 적용 가이드라인

> 작성: 최동진 (Execution Service 담당)
> 대상: 김가경, 김민석 (Core Service 담당)
> 최종 수정: 2026-02-20

---

## 1. 문서 목적

프로젝트와 관련된 학술자료를 조사한 결과, 각 담당자가 자신의 모듈에 적용할 수 있는 연구를 정리했습니다.
이 문서는 **무엇을 참조하고, 어떻게 적용하면 되는지**를 구체적으로 안내합니다.

---

## 2. 프로젝트 전체에 적용된 사항 (Execution Service — 최동진)

### 2.1 심층 방어 (Defense-in-Depth) 적용 완료

학술자료에 기반하여 Docker 실행 환경에 **다중 보안 계층**을 구현했습니다.

```
요청 → [1] Safety Guard (정적 분석) → [2] seccomp-BPF → [3] Capability → [4] Network → 실행
```

| 계층 | 구현 내용 | 학술 근거 |
|------|-----------|-----------|
| Safety Guard | 셸 명령 정적 분석, 15+ 위험 패턴 차단 | Greenberg et al. (HotOS 2025), Su & Wassermann (POPL 2006) |
| seccomp-BPF | 커널 수준 시스콜 필터링 (reboot, kexec_load 등 차단) | Wan et al. (EMSE 2019) |
| Capability | 최소 권한 원칙 (CAP_DROP ALL + 필요 권한만 추가) | Jarkas et al. (ACM Computing Surveys 2025) |
| Network | internal: true (외부 통신 완전 차단) | 기존 설계 |
| Resource | CPU 1코어, 메모리 512MB 상한 | 기존 설계 |

### 2.2 Safety Guard 학술적 근거

Safety Guard의 접근 방식은 아래 논문들과 직접 관련됩니다:

- **Greenberg et al. (HotOS 2025)** — "From Ahead-of-Time to Just-in-Time and Back Again: Static Analysis for Unix Shell Programs"
  - Safety Guard = 이 논문의 Ahead-of-Time 정적 분석에 해당
  - 논문에서 제안하는 "specification-aware runtime monitor"를 구현한 형태
  - **인용 예시**: "Greenberg et al.(2025)이 제안한 셸 프로그램의 사전 정적 분석(AoT analysis) 개념을 구현하여, 위험 명령이 Docker 컨테이너에서 실행되기 전에 차단한다."

- **Su & Wassermann (POPL 2006)** — "The Essence of Command Injection Attacks in Web Applications"
  - 명령 주입의 형식적 정의: 입력이 명령의 구문 구조를 변경할 때 공격 성립
  - Safety Guard의 차단 기준에 대한 이론적 정당화
  - **인용 예시**: "Su와 Wassermann(2006)의 명령 주입 정의에 기반하여, 사용자 정의 공격 명령이 시스템 파괴적 구문 구조로 변형되는 경우를 탐지한다."

---

## 3. Core Service 적용 가이드 — 김가경 (LLM 기반 Generator)

### 3.1 참조해야 할 논문

#### (1) PentestGPT (USENIX Security 2024, Distinguished Artifact Award)

- **논문**: Deng et al., "PentestGPT: Evaluating and Harnessing Large Language Models for Automated Penetration Testing"
- **URL**: https://www.usenix.org/conference/usenixsecurity24/presentation/deng

**핵심 교훈**:
LLM은 다단계 침투 테스트에서 **전체 컨텍스트 유지에 약하다**. GPT-4도 10단계 이상의 테스트에서 이전 결과를 잊어버림.

**해결책 — 3모듈 구조**:

```
[Reasoning Module]     [Generation Module]     [Parsing Module]
  현재 상황 분석    →    구체적 명령 생성    →    실행 결과 해석
  ATT&CK 전술 판단      셸 명령 출력           성공/실패 판단
  다음 단계 결정         도구 선택              다음 입력 구성
```

**Generator에 적용하는 방법**:

1. LLM에게 전체 시나리오를 한 번에 생성하게 하지 말 것
2. 단계별로 생성: `현재 상태 + 이전 결과 → 다음 명령 1개`
3. 각 단계의 결과를 **구조화된 JSON**으로 관리

```python
# PentestGPT 스타일 프롬프트 구조 예시
SYSTEM_PROMPT = """
당신은 ATT&CK 기반 침투 테스트 전문가입니다.
현재 상태와 이전 결과를 기반으로 다음 공격 단계를 제안하세요.

출력 형식 (JSON):
{
  "technique": "T1046",
  "reasoning": "포트 스캔으로 열린 서비스를 확인해야 합니다",
  "command": "nmap -sT -p 21,22,80 10.10.0.3",
  "expected_output": "열린 포트 목록",
  "next_if_success": "T1110 (Brute Force)",
  "next_if_failure": "T1595 (Active Scanning)"
}
"""
```

4. **중요**: Generator가 생성한 명령은 Execution Service의 Safety Guard를 통과해야 함. 생성 단계에서 파괴적 명령(rm -rf /, mkfs 등)이 나오지 않도록 LLM 프롬프트에 제약 조건을 명시

#### (2) Aurora (arXiv 2024)

- **논문**: "From Sands to Mansions: Towards Automated Cyberattack Emulation with Classical Planning and Large Language Models"
- **URL**: https://arxiv.org/abs/2407.16928

**핵심 아이디어**:
CTI(Cyber Threat Intelligence) 리포트 → 심볼릭 플래닝 → LLM으로 구체 명령 생성.

**Generator에 적용하는 방법**:

```
Aurora의 접근법:
  CTI 리포트 → [PDDL 플래너] → 추상 공격 계획 → [LLM] → 구체적 명령

우리 프로젝트에 맵핑:
  ATT&CK STIX JSON → [Collector] → 기법 목록 → [Generator/LLM] → Playbook YAML
```

Aurora는 공격 단계 간 **인과관계(causality)**를 보존합니다.
예: "포트 스캔(T1046) → 열린 SSH 확인 → Brute Force(T1110) → 유효 계정 획득 → 로그인(T1078)"

Generator에서 이 인과관계를 구현하려면:

```python
# 전/후 조건을 정의하여 논리적 순서 보장
TECHNIQUE_DEPENDENCIES = {
    "T1110": {  # Brute Force
        "preconditions": ["T1046"],  # 포트 스캔으로 SSH 열림 확인
        "provides": ["valid_credentials"]
    },
    "T1078": {  # Valid Accounts
        "preconditions": ["valid_credentials"],
        "provides": ["authenticated_session"]
    },
    "T1005": {  # Data from Local System
        "preconditions": ["authenticated_session"],
        "provides": ["exfiltrated_data"]
    }
}
```

### 3.2 실행 결과 인터페이스

Execution Service는 아래 형식으로 결과를 반환합니다. Generator에서 이전 결과를 다음 단계 입력으로 사용할 때 참조하세요:

```json
{
  "exec_id": "uuid",
  "steps": [
    {
      "technique": "T1046",
      "command": "nmap -sT -p 21,22,80 10.10.0.3",
      "status": "success",
      "output": "22/tcp open ssh\n80/tcp open http",
      "duration_seconds": 5.2
    }
  ]
}
```

`output` 필드를 파싱하여 LLM에게 다음 단계를 결정하게 할 수 있습니다.

---

## 4. Core Service 적용 가이드 — 김민석 (Collector/Converter)

### 4.1 참조해야 할 논문/도구

#### (1) Atomic Red Team (Red Canary)

- **URL**: https://github.com/redcanaryco/atomic-red-team
- **형식**: ATT&CK 기법별 YAML 테스트 정의

**Collector에 적용하는 방법**:

Atomic Red Team은 ATT&CK 기법별로 **실행 가능한 테스트**를 YAML로 정의합니다.
700+ 테스트가 이미 존재하므로, STIX JSON에서 기법 ID를 추출한 뒤 Atomic Red Team의 테스트를 매칭하면 됩니다.

```
ATT&CK STIX JSON → [Collector] → 기법 ID 목록
                                    ↓
Atomic Red Team YAML ← ← ← ← ← 매칭
                                    ↓
                              [Converter] → Playbook YAML
```

**Atomic Red Team YAML 형식 예시** (T1046 — Network Service Discovery):

```yaml
# atomics/T1046/T1046.yaml
attack_technique: T1046
display_name: Network Service Discovery
atomic_tests:
  - name: Port Scan Nmap
    auto_generated_guid: 0f3c84f9-...
    description: Scan ports using nmap
    supported_platforms:
      - linux
    input_arguments:
      host:
        description: Target host
        type: string
        default: 127.0.0.1
      port:
        description: Ports to scan
        type: string
        default: 80,443
    executor:
      command: nmap #{host} -p #{port}
      name: sh
```

**우리 Playbook으로 변환하는 방법**:

```python
def atomic_to_playbook_step(atomic_test: dict, technique_id: str) -> dict:
    """Atomic Red Team 테스트를 우리 Playbook TestStep으로 변환."""
    if "linux" not in atomic_test.get("supported_platforms", []):
        return None  # Linux만 지원

    # 입력 인자를 기본값으로 치환
    command = atomic_test["executor"]["command"]
    for arg_name, arg_def in atomic_test.get("input_arguments", {}).items():
        placeholder = "#{" + arg_name + "}"
        command = command.replace(placeholder, str(arg_def["default"]))

    # victim IP로 치환 (우리 환경)
    command = command.replace("127.0.0.1", "10.10.0.3")

    return {
        "technique": technique_id,
        "executor": atomic_test["executor"]["name"],
        "command": command,
        "target": "attacker",  # 공격 도구는 attacker에서 실행
    }
```

**활용 방법**:
1. Atomic Red Team GitHub에서 `atomics/` 디렉토리 클론
2. 각 `T*/T*.yaml` 파일을 파싱
3. `supported_platforms: linux` + `executor.name: sh|bash` 필터링
4. 우리 Playbook 형식으로 변환
5. data/playbooks/ 에 저장

#### (2) CyTEA (한국컴퓨터정보학회 2020)

- **논문**: "ATT&CK 기반 자동화된 사이버 위협 에뮬레이션" (CyTEA)
- **URL**: https://koreascience.or.kr/article/JAKO202028662597165.page

**Converter에 적용하는 방법**:

CyTEA는 ATT&CK **전술(Tactic)** 순서에 따라 기법을 자동 배열합니다.
Converter에서 기법을 Playbook으로 변환할 때, Kill Chain 순서를 적용하세요:

```python
# ATT&CK Kill Chain 순서 (전술 우선순위)
TACTIC_ORDER = {
    "reconnaissance": 1,
    "resource-development": 2,
    "initial-access": 3,
    "execution": 4,
    "persistence": 5,
    "privilege-escalation": 6,
    "defense-evasion": 7,
    "credential-access": 8,
    "discovery": 9,
    "lateral-movement": 10,
    "collection": 11,
    "command-and-control": 12,
    "exfiltration": 13,
    "impact": 14,
}

def sort_by_kill_chain(techniques: list[dict]) -> list[dict]:
    """기법을 ATT&CK Kill Chain 순서로 정렬."""
    def get_order(tech):
        # STIX에서 kill_chain_phases를 참조
        phases = tech.get("kill_chain_phases", [])
        if phases:
            phase_name = phases[0].get("phase_name", "")
            return TACTIC_ORDER.get(phase_name, 99)
        return 99
    return sorted(techniques, key=get_order)
```

이렇게 하면 Playbook이 실제 공격 시나리오의 논리적 순서를 따릅니다:
```
1. 정찰 (nmap 포트 스캔)
2. 초기 접근 (SSH brute force)
3. 실행 (명령 실행)
4. 권한 상승 (sudo 악용)
5. 수집 (민감 파일 탈취)
```

### 4.2 STIX → Playbook 변환 시 주의사항

Execution Service의 Safety Guard가 차단하는 명령이 있으므로, Converter에서 생성하는 명령에 아래 패턴이 포함되지 않도록 주의하세요:

| 차단 패턴 | 예시 |
|-----------|------|
| `rm -rf /` (재귀 삭제 + 시스템 경로) | `rm -rf /etc`, `rm -rf /home` |
| `mkfs` (파일시스템 포맷) | `mkfs.ext4 /dev/sda` |
| `dd of=/dev/sdX` (블록 디바이스 덮어쓰기) | `dd if=/dev/zero of=/dev/sda` |
| `chmod -R 777 /` (재귀 권한 변경) | `chmod -R 777 /etc` |
| `fork bomb` | `:(){ :\|:& };:` |

이 명령들은 공격 시뮬레이션에서도 **실행할 필요가 없습니다**. 시뮬레이션의 목표는 "공격 성공 여부를 확인"하는 것이지 "실제로 시스템을 파괴"하는 것이 아닙니다.

---

## 5. 논문/발표 공동 활용 자료

### 5.1 평가 프레임워크

Landauer et al. (TrustCom 2024) "Red Team Redemption" 논문의 평가 방법론을 우리 프로젝트에 적용합니다.

#### 비교 대상 도구

| 도구 | 유형 | 특징 |
|------|------|------|
| MITRE CALDERA | 적대적 에뮬레이션 | 에이전트 기반, 자동 의사결정 |
| Atomic Red Team | 탐지 테스트 | YAML 기반 단위 테스트, 700+ 기법 |
| Infection Monkey | BAS | 웜 기반 자동 전파, 네트워크 평가 |
| **본 시스템** | **LLM 기반 시뮬레이터** | **LLM 생성 + Docker 격리 + Safety Guard** |

#### 평가 항목 (Red Team Redemption 기반)

**A. 기법 커버리지**

| 항목 | CALDERA | Atomic RT | 본 시스템 |
|------|---------|-----------|-----------|
| 지원 ATT&CK 기법 수 | 200+ | 700+ | Docker 호환 기법 |
| 커널 수준 공격 | O | O | X (Docker 한계) |
| 네트워크 공격 | O | O | O |
| 사용자 수준 공격 | O | O | O |

**B. 자동화 수준**

| 항목 | CALDERA | Atomic RT | 본 시스템 |
|------|---------|-----------|-----------|
| 시나리오 자동 생성 | X (수동 편성) | X (사전 정의) | **O (LLM 생성)** |
| 실행 자동화 | O | 반자동 | O |
| 결과 자동 분석 | 부분적 | X | 계획 중 |

**C. 안전성**

| 항목 | CALDERA | Atomic RT | 본 시스템 |
|------|---------|-----------|-----------|
| 명령 수준 안전 검증 | X | X | **O (Safety Guard)** |
| 실행 환경 격리 | 에이전트 의존 | 환경 의존 | **O (Docker 격리)** |
| 시스콜 필터링 | X | X | **O (seccomp-BPF)** |
| Capability 제한 | X | X | **O (최소 권한)** |
| 네트워크 격리 | X | X | **O (internal: true)** |

**D. 확장성**

| 항목 | CALDERA | Atomic RT | 본 시스템 |
|------|---------|-----------|-----------|
| 커스텀 공격 추가 | 플러그인 | YAML | YAML |
| Playbook 형식 | 독자 형식 | YAML | YAML (호환 가능) |
| API 제공 | O | X | O (FastAPI) |

**핵심 차별점**: 본 시스템은 CALDERA/Atomic Red Team이 제공하지 않는 **명령 수준 안전 검증(Safety Guard) + 다중 보안 계층(seccomp + Capability + Network)**을 갖추고 있습니다.

### 5.2 논문 관련 연구(Related Work) 섹션 인용 목록

#### 공격 시뮬레이션 프레임워크
1. Miller et al. (2018) "Automated Adversary Emulation: A Case for Planning and Acting with Unknowns" — CALDERA 기초 논문
2. Landauer et al. (2024) "Red Team Redemption: A Structured Comparison of Open-Source Tools for Adversary Emulation" — 도구 비교 프레임워크
3. Landauer et al. (2026) "AttackMate: Realistic Emulation and Automation of Cyber Attack Scenarios" — 현실적 로그 생성

#### 셸 명령 안전 분석
4. Greenberg et al. (2025) "From Ahead-of-Time to Just-in-Time: Static Analysis for Unix Shell Programs" — Safety Guard 개념과 직접 대응
5. Su & Wassermann (2006) "The Essence of Command Injection Attacks in Web Applications" — 명령 주입의 형식적 정의
6. Greenberg & Blatt (2020) "Executable Formal Semantics for the POSIX Shell" — 셸 의미론 기초

#### 컨테이너 보안
7. Jarkas et al. (2025) "A Container Security Survey: Exploits, Attacks, and Defenses" — 컨테이너 위협 분류
8. Wan et al. (2019) "Practical and Effective Sandboxing for Linux Containers" — seccomp-BPF 샌드박싱

#### LLM 기반 보안 도구
9. Deng et al. (2024) "PentestGPT: Evaluating and Harnessing Large Language Models for Automated Penetration Testing" — LLM 침투 테스트 벤치마크
10. Aurora (2024) "From Sands to Mansions: Automated Cyberattack Emulation with Planning and LLMs" — 심볼릭 플래닝 + LLM

#### 한국어 문헌
11. CyTEA (2020) "ATT&CK 기반 자동화된 사이버 위협 에뮬레이션" — 한국 학술 직접 비교
12. KIISC (2025) "사이버 공격 및 방어 시뮬레이션 연구 동향" — 국내 연구 서베이
13. 오윤경, 곽진 (2025) "MITRE ATT&CK 기반 자동화된 Red Team 공격 시뮬레이션 설계 및 구현"

---

## 6. 작업 체크리스트

### 김가경 (Generator)
- [ ] PentestGPT 논문 읽기 (특히 Section 4: 3모듈 구조)
- [ ] Aurora 논문 읽기 (특히 Section 3: 인과관계 보존)
- [ ] LLM 프롬프트에 단계별 생성 구조 적용
- [ ] 생성 명령에 Safety Guard 차단 패턴이 포함되지 않도록 프롬프트 제약 추가
- [ ] Execution Service StepResult의 output 필드를 파싱하여 다음 단계 결정에 활용

### 김민석 (Collector/Converter)
- [ ] Atomic Red Team GitHub 클론 (`git clone https://github.com/redcanaryco/atomic-red-team`)
- [ ] Linux/bash 호환 테스트 목록 추출 스크립트 작성
- [ ] Atomic YAML → Playbook YAML 변환기 구현
- [ ] CyTEA 논문 읽기 (Kill Chain 순서 정렬 로직)
- [ ] Converter에 전술 순서 정렬(sort_by_kill_chain) 적용

### 공동
- [ ] 평가 프레임워크(섹션 5.1)로 프로젝트 평가 수행 (발표 전)
- [ ] 관련 연구 인용 목록(섹션 5.2)을 논문 초안에 반영
