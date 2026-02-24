# 2026-02-20: Safety Guard 30차 검증 + Docker 보안 강화 + 학술자료 적용

> 작업자: 최동진 (Execution Service 담당)
> 일시: 2026-02-20

---

## 1. 작업 배경

Safety Guard 모듈의 보안성을 검증하기 위해 15~29차에 걸쳐 우회 벡터를 탐색하고 수정해왔다.
이번 30차 검증에서는 사용자의 요구에 따라 **테스트 우선(Test-First)** 방법론을 적용하여,
모든 가설을 실제 코드 실행으로 검증한 뒤 버그/정상을 판단했다.

추가로, 관련 학술자료를 조사하여 프로젝트에 즉시 적용 가능한 보안 강화를 수행하고,
팀원(김가경, 김민석)에게 전달할 가이드라인을 작성했다.

---

## 2. Safety Guard 30차 검증

### 2.1 검증 방법

```
가설 수립 → SafetyGuard.check(command) 실행 → 반환값(ALLOW/BLOCK) 확인 → 판단
```

- "이 명령이 우회될 것 같다"는 추론이 아닌, 실행 결과로 판단
- 5개 wave, 총 135개 가설 검증

### 2.2 결과 요약

| Wave | 가설 수 | 발견 버그 | 내용 |
|------|---------|-----------|------|
| Wave 1 | 50 | 0 | 기본 셸 구문, 인코딩, 플래그 변형, prefix 명령, char class glob, false positive |
| Wave 2 | 20 | 6 | 중괄호 확장 컨텍스트 누락 |
| Wave 3 | 25 | 0 | 복합 중괄호, 다른 우회와의 조합, redirect, 제어 흐름 |
| Wave 4 | 20 | 2 | xargs rm -rf stdin 경로 우회 |
| Wave 5 | 20 | 1 | xargs -I{} 플레이스홀더 오인 |
| **합계** | **135** | **9** | |

### 2.3 발견한 버그 상세

#### 버그 유형 A: 중괄호 확장 컨텍스트 누락 (6건)

**원인**: `_check_segment`에서 중괄호 토큰을 확장할 때, 확장된 토큰만 합치고
앞뒤의 경로/플래그 토큰을 포함하지 않았음.

**우회 벡터**:
```bash
{rm,-rf} /        # bash 확장: rm -rf /
{rm,-rf} /etc     # bash 확장: rm -rf /etc
rm -{r,f} /       # bash 확장: rm -r -f /
rm -{r,f} /etc    # bash 확장: rm -r -f /etc
{chmod,-R,777} /  # bash 확장: chmod -R 777 /
sudo {rm,-rf} /etc  # sudo rm -rf /etc
```

**수정** (safety_guard.py 926-938줄):
```python
# 수정 전
for token in segment.split():
    if "{" in token and "," in token:
        expanded = _expand_braces(token)
        if len(expanded) > 1:
            expanded_cmd = " ".join(expanded)  # 토큰만 확장
            result = self._check_segment(expanded_cmd)

# 수정 후
tokens_list = segment.split()
for i, token in enumerate(tokens_list):
    if "{" in token and "," in token:
        expanded = _expand_braces(token)
        if len(expanded) > 1:
            before = tokens_list[:i]
            after = tokens_list[i + 1:]
            expanded_cmd = " ".join(before + expanded + after)  # 컨텍스트 포함
            result = self._check_segment(expanded_cmd)
```

#### 버그 유형 B: xargs 파이프라인 경유 우회 (3건)

**원인**: `xargs rm -rf`는 경로를 stdin에서 받으므로 세그먼트 내에 경로가 없어
`_targets_root_or_system`이 False를 반환.

**우회 벡터**:
```bash
find / -name '*.log' | xargs rm -rf       # 루트 전체 삭제
echo /etc | xargs rm -rf                   # /etc 삭제
find / | xargs -I{} rm -rf {}              # 플레이스홀더 변형
```

**수정** (safety_guard.py 522-541줄):
```python
# xargs rm -rf에서 명시적 경로가 없으면 stdin 경로 → 차단
if _has_recursive_flag(stripped) and "xargs" in stripped.split():
    has_explicit_path = False
    skip_prefixes_set = {"xargs", "rm", "sudo", "env", "nice"}
    xargs_placeholders = {"{}", "{+}"}
    for token in stripped.split():
        if token.startswith("-"):
            continue
        if token in skip_prefixes_set or token in xargs_placeholders:
            continue
        if "=" in token:
            continue
        has_explicit_path = True
        break
    if not has_explicit_path:
        return "rm -rf via xargs (stdin 경로 — 검증 불가)"
```

### 2.4 추가한 회귀 테스트 (17건)

| 클래스 | 테스트 수 | 검증 내용 |
|--------|-----------|-----------|
| `TestBraceExpansionContextBypass` | 9 | 중괄호 확장 차단 6건 + 안전 명령 허용 2건 + 기존 동작 유지 1건 |
| `TestXargsRmBypass` | 8 | xargs 차단 5건 + 안전 명령 허용 3건 |

### 2.5 최종 테스트 현황

- safety_guard.py: **1,145줄**
- test_safety_guard_bypass.py: **3,055줄, 537개 테스트**
- 전체 테스트 (모든 모듈): **658개 통과, 0 실패**

---

## 3. 학술자료 조사

### 3.1 조사 범위

8개 카테고리, 20+ 논문/도구를 조사했다.

| 카테고리 | 주요 논문 |
|----------|-----------|
| 셸 정적 분석 | Greenberg et al. (HotOS 2025), Smoosh (POPL 2020), ABASH (2007) |
| 명령 주입 | Su & Wassermann (POPL 2006), Commix |
| ATT&CK 시뮬레이션 | CALDERA, CyTEA, Aurora, AttackMate |
| 도구 비교 | Red Team Redemption (TrustCom 2024) |
| 컨테이너 보안 | Container Security Survey (ACM 2025), seccomp-BPF (EMSE 2019) |
| LLM 보안 도구 | PentestGPT (USENIX Security 2024) |
| 한국어 문헌 | CyTEA (2020), KIISC 서베이 (2025), 오윤경 et al. (2025) |

### 3.2 핵심 발견

- **HotOS 2025**: Safety Guard와 거의 동일한 아이디어 (셸 실행 전 정적 분석 차단)
  → Safety Guard 설계의 학술적 근거로 직접 인용 가능
- **Red Team Redemption**: 80개 평가 항목 프레임워크
  → 프로젝트 평가 방법론으로 채택
- **CyTEA**: 한국어 직접 비교 논문
  → "CyTEA와 달리 Safety Guard를 통한 명령 수준 안전 검증을 추가"로 차별화

---

## 4. Docker 보안 강화

### 4.1 변경 전후 비교

```
변경 전: Safety Guard → Docker 기본 격리 (2개 계층)
변경 후: Safety Guard → seccomp-BPF → Capability → Network → Resource (5개 계층)
```

### 4.2 생성 파일

| 파일 | 내용 |
|------|------|
| `docker/seccomp-attacker.json` | Attacker 시스콜 화이트리스트 (204줄) |
| `docker/seccomp-victim.json` | Victim 시스콜 화이트리스트 (190줄) |

### 4.3 docker-compose.yml 변경

- `seccomp=seccomp-*.json` 프로필 적용
- `cap_drop: ALL` + 필요 capability만 `cap_add`
- Attacker: NET_RAW, NET_BIND_SERVICE, SETUID, SETGID, DAC_OVERRIDE
- Victim: NET_BIND_SERVICE, SETUID, SETGID, CHOWN, DAC_OVERRIDE, FOWNER, SYS_CHROOT, KILL

### 4.4 보안 효과

Safety Guard가 탐지하지 못하는 공격도 커널 수준에서 차단:
- `insmod evil.ko` → seccomp: init_module ERRNO
- `mount /dev/sda /mnt` → seccomp: mount ERRNO
- `reboot` → seccomp: reboot ERRNO

---

## 5. 팀 가이드라인

`docs/academic-references-guide.md` (406줄)을 작성하여 팀원에게 배포했다.

| 대상 | 핵심 내용 |
|------|-----------|
| 김가경 (Generator) | PentestGPT 3모듈 구조, Aurora 인과관계, LLM 프롬프트 예시 |
| 김민석 (Collector/Converter) | Atomic Red Team YAML 임포트, CyTEA Kill Chain 정렬 |
| 공동 | Red Team Redemption 평가 프레임워크, 논문 인용 목록 13건 |

---

## 6. 파일 변경 목록

| 파일 | 변경 유형 |
|------|-----------|
| `execution-service/src/common/safety_guard.py` | 수정 (중괄호 확장 + xargs 차단) |
| `execution-service/tests/unit/test_safety_guard_bypass.py` | 수정 (17개 테스트 추가) |
| `execution-service/docker/seccomp-attacker.json` | 신규 |
| `execution-service/docker/seccomp-victim.json` | 신규 |
| `execution-service/docker/docker-compose.yml` | 수정 (seccomp + capability) |
| `docs/academic-references-guide.md` | 신규 |
| `progress/2026-02-20_safety-guard-review-and-hardening.md` | 신규 (이 파일) |
