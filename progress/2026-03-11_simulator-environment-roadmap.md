# 2026-03-11: 시뮬레이터 환경 고도화 로드맵

## 1) 기준 문서

- 1순위: `progress/execution-service-roadmap.md`
- 2순위: `docs/plans/2026-02-06-implementation-plan.md`
- 3순위: `docs/plans/2026-02-06-attack-simulator-architecture-design.md`
- 보완 문서: `progress/2026-03-11_environment-profile-and-bootstrap-plan.md`

> 이 문서는 기존 Execution Service 로드맵을 대체하지 않는다.
> 현재 구현된 "LLM -> DSL/Playbook -> Docker/VM 실행" 파이프라인 위에
> "환경 프로파일", "환경 인지형 생성", "자동 진단/설치", "정책형 Safety Guard"를
> 추가하기 위한 보완 로드맵이다.

---

## 2) plan baseline vs current state

### 목표 상태

- baseline:
  - 사용자가 공격 목표를 입력한다.
  - 시스템이 현재 환경 프로파일을 반영해 시나리오를 생성한다.
  - 동일한 공격 목표라도 환경에 따라 성공/실패/차단 분포가 달라진다.
  - Docker와 VM 모두 `vulnerable` / `defended` 프로파일을 가진다.
  - Safety Guard는 "전역/호스트 파괴 차단"과 "시나리오 범위 허용"을 분리해 판단한다.
  - Dashboard에서 환경 프로파일별 결과 비교가 가능하다.
  - 개발자는 `doctor/bootstrap/verify`로 환경 가능 여부를 빠르게 판정할 수 있다.

### 현재 상태

- current:
  - LLM -> DSL/Playbook -> Docker/VM 파이프라인은 동작한다. `met`
  - Docker 경로 실실행, SSE 로그, 결과 저장은 검증되었다. `met`
  - VM Executor는 KVM 가능한 호스트에서 정상동작한다. `met`
  - 환경은 단일 고정 취약 랩에 가깝다. `unmet`
  - 생성기는 환경의 방어 요소를 반영하지 않는다. `unmet`
  - Safety Guard는 파괴 범위 정책보다 "강한 차단기"에 가깝다. `partial`
  - 환경 설치/준비도는 부분 자동화만 있다. `partial`

### 핵심 판단

- 현재 구조는 "기능 데모"로는 충분하다.
- 하지만 "의미 있는 시뮬레이터"가 되려면 환경 프로파일과 환경 인지형 생성이 필요하다.
- 다음 단계는 `환경 프로파일 -> Safety Guard 재정의 -> 생성기 강화 -> 비교 평가 -> doctor/bootstrap`
  순서로 가는 것이 맞다.

---

## 3) 최종 목표 정의

### 3-1. 제품 수준 목표

1. 동일 공격 목표에 대해 환경 조건이 결과를 바꾼다.
2. 공격 성공 자체보다 "환경에 맞는 적응"이 더 중요한 평가 지표가 된다.
3. 안전하지 않은 전역 파괴 명령은 계속 차단하되, 시나리오 범위 내 영향은 허용한다.
4. 실습/데모/평가를 위한 2x2 환경 매트릭스를 제공한다.

### 3-2. 환경 매트릭스

| Runtime | Vulnerable | Defended |
|---------|------------|----------|
| Docker | 웹/SSH/파일 수집 중심 취약 랩 | 일부 취약점 비활성화, 권한/서비스 강화 |
| VM | 커널/루트킷/권한상승 중심 취약 랩 | 커널 모듈/권한/감사 설정 강화 |

### 3-3. 결과 매트릭스

각 실행은 아래 결과가 섞여 나오는 것이 목표다.

- `SUCCESS`: 환경 조건에 맞게 공격 단계가 성공
- `FAILED`: 환경 제약 때문에 실패
- `BLOCKED`: Safety Guard 또는 정책에 의해 차단

---

## 4) 권장 담당 분리

### 4-1. 사용자 담당 권장 범위 (Core/LLM/DSL)

이 문서 기준으로 사용자가 맡는 것이 가장 합당한 범위는 아래다.

1. 공격 목표 체계 정리
   - 공격 입력을 자유 텍스트에서 `권한상승 중심 목표`로 정규화
   - 상위 목표와 하위 단계 목표 정의

2. 환경 인지형 LLM 생성
   - `environment_profile`, `environment_facts`를 입력으로 받는 생성기 설계
   - 탐색 중심 시나리오 생성 흐름 정의
   - "전주기 탐색 후 권한상승" 기본 구조 설계

3. LLM 모델 교체/평가
   - 기존 Ollama 의존 축소
   - 더 나은 모델 백엔드 선정
   - 모델별 생성 품질 비교 기준 설계

4. CAPEC/PoC/RAG 기반 시나리오 강화
   - 기법 설명만 아니라 실제 공격 경로/PoC 문맥을 활용
   - step 간 유기성 강화
   - command 다양성과 구체성 향상

5. DSL 품질 기준 정리
   - step 간 선후관계
   - 목표/전제조건/기대결과
   - 성공/실패/차단 평가 기준

### 4-2. Execution 담당 권장 범위

1. Docker/VM profile 구현
2. Safety Guard 정책 재정의
3. environment setup API/facts collector
4. 결과 저장/비교 UI
5. doctor/bootstrap/verify

### 4-3. 공동 작업 범위

1. 공통 모델 스키마
2. profile별 생성-실행 E2E 기준
3. 데모/보고서용 평가 지표

---

## 5) 핵심 설계 원칙

### 원칙 1. 취약 환경은 필요하지만 단일 취약 환경으로 끝내지 않는다

- `vulnerable` 프로파일은 파이프라인 재현성과 데모를 위해 유지
- `defended` 프로파일은 시뮬레이터의 평가 가치를 위해 추가

### 원칙 2. Safety Guard는 "모든 파괴 차단"이 아니라 "전역 파괴 차단"이다

- 허용:
  - victim 내부 한정 파일 암호화/삭제
  - 서비스 중지
  - VM 내부 rootkit 데모
- 차단:
  - 루트 파일시스템 전역 파괴
  - 블록 디바이스 덮어쓰기
  - fork bomb
  - 호스트/공용 리소스 손상 가능 작업

### 원칙 3. LLM은 환경 facts를 입력으로 받아야 한다

- 환경 정보 없이 생성된 시나리오는 "환경 적합성"을 평가하기 어렵다.
- 프롬프트는 "현재 가능한 경로"와 "닫힌 경로"를 함께 받아야 한다.

### 원칙 4. Docker 우선, VM 확장 후행

- 피드백 루프가 빠른 Docker에서 먼저 profile/facts/prompt/policy를 안정화
- 그 후 VM에 동일 개념을 적용

---

## 6) 단계별 로드맵

### Phase 0. 정책 재정의

**목표**
- Safety Guard의 역할을 "파괴적 명령 차단기"에서 "범위 기반 정책 엔진"으로 재정의

**산출물**
- `Hard Safety Floor` 정책표
- `Scoped Allow` 정책표
- `Simulated Impact` 정책표

**주요 작업**
- 전역/호스트 손상 명령 목록 확정
- victim 범위 허용 경로 목록 확정
- Docker/VM별 허용 영향 범위 정의

**완료 기준**
- 위험 명령이 `hard block / scoped allow / simulated impact`로 분류됨
- Safety Guard 재설계 지침이 문서화됨

### Phase 1. 환경 프로파일 모델

**목표**
- 단일 취약 랩을 프로파일 가능한 환경 모델로 승격

**산출물**
- `EnvironmentProfileSummary`
- 프로파일 YAML 4종 이상
- profile/facts 공통 모델

**주요 작업**
- `baseline_vulnerable`
- `docker_defended`
- `vm_vulnerable`
- `vm_defended`
- 선택적으로 `evaluation_mixed`

**완료 기준**
- API와 내부 모델에서 `environment_profile`을 처리 가능
- setup/query 시 현재 프로파일을 조회 가능

### Phase 2. Docker 프로파일 구현

**목표**
- Docker victim/attacker를 profile 기반으로 재구성

**산출물**
- Docker victim profile overlay
- profile-aware setup API
- Docker facts collector

**주요 작업**
- CGI on/off
- SSH password auth on/off
- root login on/off
- 민감 파일 권한 차등
- directory listing on/off

**완료 기준**
- 동일 Docker 런타임에서 vulnerable/defended 차이가 확인됨
- facts API가 현재 열린 경로를 노출함

### Phase 3. VM 프로파일 구현

**목표**
- VM에도 취약/방어 프로파일을 부여

**산출물**
- VM provisioning profile
- VM facts collector
- KVM 호스트용 verify flow

**주요 작업**
- Golden Image + overlay 기반 profile 적용
- 커널 모듈/권한/로그 정책 차등
- SSH/서비스/파일 권한 차등

**완료 기준**
- VM vulnerable/defended 실행 차이가 확인됨
- readiness 유지 + profile 적용 확인

### Phase 4. 환경 인지형 생성기

**목표**
- LLM이 환경 조건을 반영해 성공 가능성이 있는 경로를 생성

**산출물**
- 확장된 GenerateRequest
- 새 프롬프트 템플릿
- 환경 facts 기반 post-processing 규칙

**주요 작업**
- `environment_profile`
- `environment_facts`
- `attack_goal`
- `optimization_target`
- 환경 facts 기반 few-shot 예시 추가

**완료 기준**
- 같은 공격 유형이라도 profile별 생성 결과가 달라짐
- defended 환경에서는 닫힌 경로를 남발하지 않음

### Phase 5. 실행 결과 평가 모델

**목표**
- 결과를 단순 성공률이 아닌 환경 적합성 관점으로 비교

**산출물**
- 환경 스냅샷 포함 실행 결과
- profile별 비교 API
- Dashboard 비교 화면

**주요 작업**
- result/log에 profile 기록
- blocked/failure/success 분리
- profile별 success rate 비교

**완료 기준**
- 동일 시나리오의 profile별 결과 차이가 UI/API에서 확인 가능

### Phase 6. doctor / bootstrap / verify

**목표**
- 개발자와 발표자가 자신의 환경 가능 여부를 빠르게 판정

**산출물**
- `make env-doctor`
- `make bootstrap-docker`
- `make bootstrap-vm`
- `make env-verify-docker`
- `make env-verify-vm`

**주요 작업**
- OS/권한/패키지 점검
- Docker compose warm-up
- VM 골든이미지/overlay 준비
- host.docker.internal reachability 확인

**완료 기준**
- 신규 환경에서도 1~2개의 명령으로 가능 여부 판단 가능

### Phase 7. 평가/데모 재정렬

**목표**
- 기존 데모를 "환경 차이를 보여주는 시뮬레이터"로 재구성

**산출물**
- Docker vulnerable vs defended 비교 데모
- VM vulnerable vs defended 비교 데모
- Safety Guard 차단 데모

**완료 기준**
- 발표에서 "왜 이 프로젝트가 단순 재생기가 아닌지" 설명 가능

---

## 7) 성공 지표

### 최소 성공 지표

1. Docker vulnerable/defended 2개 프로파일이 실제로 다르게 동작한다.
2. 같은 공격 목표를 profile별로 생성하면 서로 다른 시나리오가 나온다.
3. Safety Guard가 전역 파괴는 막고, victim 범위 파괴는 정책적으로 허용한다.
4. Dashboard에서 profile별 결과 비교가 가능하다.

### 확장 성공 지표

1. VM vulnerable/defended 2개 프로파일이 실제로 다르게 동작한다.
2. 같은 시나리오의 `success/failure/blocked` 분포가 profile별로 차이나는 것을 통계로 보여줄 수 있다.
3. doctor/bootstrap 흐름으로 온보딩 시간이 줄어든다.

---

## 8) 리스크와 대응

### 리스크 1. 환경 프로파일이 너무 복잡해짐

- 대응:
  - Docker 2종부터 시작
  - VM은 Docker 안정화 후 확장

### 리스크 2. Safety Guard 완화가 실제 위험을 높임

- 대응:
  - `Hard Safety Floor`는 절대 완화하지 않음
  - victim 범위 허용도 whitelist 기반으로 제한

### 리스크 3. LLM이 환경 facts를 무시함

- 대응:
  - post-processing으로 강제 보정
  - profile별 deterministic fallback 유지

### 리스크 4. 온보딩 자동화가 OS 차이 때문에 깨짐

- 대응:
  - 자동 설치보다 `doctor + actionable guidance`를 우선
  - BIOS/KVM은 안내 후 중단

---

## 9) 다음 작업 우선순위

1. Phase 0: Safety Guard 정책 재정의
2. Phase 1: 환경 프로파일 모델
3. Phase 2: Docker vulnerable/defended
4. Phase 4: 환경 인지형 생성기
5. Phase 5: 결과 비교 UI/API
6. Phase 6: doctor/bootstrap/verify
7. Phase 3: VM vulnerable/defended

### 사용자 착수 우선순위

사용자가 맡을 범위만 따로 보면 이 순서가 맞다.

1. 공격 목표를 `권한상승 중심`으로 재정의
2. 환경 facts를 입력으로 받는 생성기 인터페이스 확정
3. Ollama 대체 모델 후보 선정과 평가 기준 수립
4. CAPEC/PoC 기반 RAG 또는 예시 데이터 설계
5. DSL step 품질 기준과 평가 rubric 확정

---

## 10) 최종 판단

- 이 로드맵은 현재 파이프라인을 부정하지 않는다.
- 오히려 현재 구현을 "기능 데모"에서 "환경 적합성 평가 시뮬레이터"로 끌어올리는 방향이다.
- 핵심은 `취약/방어 환경 분리`, `Safety Guard 정책 재정의`, `환경 인지형 LLM`의 결합이다.
