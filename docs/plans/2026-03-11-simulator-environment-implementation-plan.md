# 시뮬레이터 환경 프로파일 구현 계획

**작성일:** 2026-03-11
**목표:** 기존 공격 재연 파이프라인에 환경 프로파일, 정책형 Safety Guard, 환경 인지형 생성기, 자동 진단/설치를 추가한다.

> 이 문서는 `progress/2026-03-11_simulator-environment-roadmap.md`의 구현 계획서다.
> 다른 Codex가 바로 작업할 수 있도록 파일 단위 변경 범위와 검증 기준을 명시한다.

---

## 1. 구현 원칙

1. 기존 `LLM -> DSL/Playbook -> Execution -> Dashboard` 파이프라인은 유지한다.
2. 기존 Demo 1/2 동작을 깨지 않는다.
3. 먼저 Docker에서 profile/facts/prompt/policy를 안정화한다.
4. VM은 같은 개념을 후행 적용한다.
5. Safety Guard는 "전역 파괴 차단"과 "victim 범위 허용"을 분리한다.

---

## 2. 권장 담당 분리

### 2-1. 사용자 담당 권장 범위

사용자가 맡는 범위는 Core/LLM/DSL 중심으로 두는 것이 가장 맞다.

1. 입력 목표 정규화
   - 자유 텍스트 공격 목표를 권한상승 중심 목표 구조로 정리
2. 환경 인지형 생성 인터페이스
   - `environment_profile`, `environment_facts`, `attack_goal`
3. 모델 백엔드 교체/평가
   - Ollama 대체 후보 선정
   - 품질/비용/지연시간 비교
4. CAPEC/PoC 기반 시나리오 강화
   - retrieval context 설계
   - step 간 연결성 향상
5. DSL 품질 기준
   - 단계 간 의존성
   - 성공 기준
   - 차단 기준

### 2-2. Execution 담당 권장 범위

1. 환경 프로파일 구현
2. Safety Guard 정책 엔진화
3. setup/facts/result API
4. doctor/bootstrap/verify
5. Dashboard 결과 비교

### 2-3. 공동 합의 필요 범위

1. profile/facts 공통 스키마
2. success/failure/blocked 판정 규칙
3. Demo 시나리오와 평가 지표

---

## 3. plan baseline vs current state

### baseline

- 환경은 `runtime x security posture`로 표현된다.
- 생성기는 현재 환경 facts를 입력으로 받는다.
- Safety Guard는 정책 테이블 기반으로 `ALLOW / BLOCK / SIMULATE`를 판정한다.
- 결과에는 환경 프로파일과 차단 사유가 기록된다.
- 개발자는 `doctor/bootstrap/verify` 명령으로 환경을 준비한다.

### current

- runtime 선택(Docker/VM)은 있다. `met`
- generation_profile(`lab_safe/vm_safe/hybrid_lab`)은 있다. `met`
- environment_profile 개념은 없다. `unmet`
- environment_facts 입력은 없다. `unmet`
- Safety Guard는 global hard block 위주다. `partial`
- doctor/bootstrap 체계는 없다. `unmet`

---

## 4. 작업 분해

### Task 1. 공통 모델 확장

1. risk
   - 환경 프로파일이 요청/결과 모델에 없으면 각 서비스가 독자적으로 해석해 불일치가 발생한다.

2. file/line evidence
   - 실행 옵션과 결과는 현재 `shared/models.py`에서 정의된다.
   - `shared/models.py:116`
   - `shared/models.py:190`
   - 생성 요청은 `app/routes/scenario.py`에서 정의된다.
   - `app/routes/scenario.py:13`

3. change task
   - `shared/models.py`
     - `EnvironmentProfile` enum 추가
     - `EnvironmentFact` 또는 `EnvironmentProfileSummary` 모델 추가
     - `ExecuteRequest` / `ExecutionResult`에 environment profile/facts 필드 추가
   - `app/routes/scenario.py`
     - `GenerateRequest`에 `environment_profile`, `environment_facts`, `attack_goal` 추가

4. verification criteria
   - Pydantic validation 테스트 추가
   - legacy 요청과의 호환 유지

### Task 2. 환경 프로파일 파일 추가

1. risk
   - 코드에 하드코딩하면 환경 차이를 테스트/확장하기 어렵다.

2. file/line evidence
   - 현재 victim 취약 설정은 Dockerfile에 직접 박혀 있다.
   - `execution-service/docker/victim/Dockerfile:42`

3. change task
   - 신규 디렉토리:
     - `execution-service/config/environment_profiles/`
   - 파일:
     - `docker_vulnerable.yaml`
     - `docker_defended.yaml`
     - `vm_vulnerable.yaml`
     - `vm_defended.yaml`
   - profile에 최소 포함:
     - ssh root login
     - password auth
     - CGI enabled
     - directory listing
     - secret file visibility
     - allowed impact scope

4. verification criteria
   - YAML 로더 테스트
   - 없는 profile 요청 시 명확한 에러 반환

### Task 3. Docker victim profile overlay

1. risk
   - 현재는 Docker victim이 항상 동일 설정으로 빌드된다.

2. file/line evidence
   - 취약 SSH/CGI/파일 권한이 Dockerfile에서 고정 설정된다.
   - `execution-service/docker/victim/Dockerfile:45`
   - `execution-service/docker/victim/Dockerfile:53`
   - `execution-service/docker/victim/Dockerfile:61`
   - `execution-service/docker/victim/Dockerfile:74`

3. change task
   - `execution-service/docker/victim/Dockerfile`
     - base image 역할만 남기고 고정 취약 설정을 profile script로 이동
   - `execution-service/docker/victim/entrypoint.sh`
     - 시작 시 profile 적용
   - 신규:
     - `execution-service/docker/victim/profiles/vulnerable.sh`
     - `execution-service/docker/victim/profiles/defended.sh`
   - 필요 시 attacker도 profile hook 추가

4. verification criteria
   - vulnerable에서 CGI `id` 실행 성공
   - defended에서 동일 경로 실패
   - vulnerable/defended 모두 기본 서비스 부팅은 성공

### Task 4. Docker environment setup API 확장

1. risk
   - profile 적용이 setup API와 분리되면 실제 실행 환경과 UI/생성기 환경이 어긋난다.

2. file/line evidence
   - 환경 API는 현재 setup/delete만 제공한다.
   - `execution-service/src/api/server.py:322`
   - `execution-service/src/api/server.py:347`
   - Orchestrator는 Docker 환경 lifecycle만 관리한다.
   - `execution-service/src/orchestrator/execution_orchestrator.py:157`
   - `execution-service/src/orchestrator/execution_orchestrator.py:201`

3. change task
   - `POST /api/environments/setup`
     - profile 입력 추가
   - `GET /api/environments`
     - 현재 active profile과 facts 반환
   - Orchestrator가 setup profile을 기억하도록 상태 저장 추가

4. verification criteria
   - setup 후 profile이 API 응답에 반영
   - 실행 결과에도 같은 profile이 기록

### Task 5. environment facts collector

1. risk
   - 생성기가 환경을 모르면 profile 이름만으로는 충분히 좋은 시나리오를 만들기 어렵다.

2. file/line evidence
   - 현재 생성기는 템플릿 맵만 본다.
   - `app/llm/generator.py:211`
   - `app/llm/generator.py:243`

3. change task
   - 신규:
     - `execution-service/src/common/environment_facts.py`
   - Docker/VM 각각에서 facts 수집:
     - CGI available
     - SSH auth mode
     - victim reachable ports
     - known secret file locations
     - restricted paths
   - `GET /api/environments` 또는 별도 `GET /api/environments/facts`로 노출

4. verification criteria
   - vulnerable/defended에서 facts 결과가 달라야 함
   - facts shape는 생성기 입력과 일치해야 함

### Task 6. LLM 생성기 입력/프롬프트 확장

1. risk
   - 환경 facts를 모델에 넣지 않으면 profile만 늘어나고 생성 품질은 그대로일 수 있다.

2. file/line evidence
   - 생성 입력은 현재 attack_type/target_os/num_steps/generation_profile 수준이다.
   - `app/routes/scenario.py:13`
   - few-shot/system prompt는 환경 facts를 전제로 하지 않는다.
   - `app/llm/templates/system_prompt.txt`
   - `app/llm/templates/few_shot_examples.yaml`

3. change task
   - `app/routes/scenario.py`
     - environment_profile/facts를 generator에 전달
   - `app/llm/generator.py`
     - facts-aware selection
     - closed path 제거
     - fallback template를 facts 기반으로 선택
   - 템플릿 문구 개편:
     - 열린 공격면 우선
     - 닫힌 경로는 대체 경로 탐색
     - 전역 파괴는 제외

4. verification criteria
   - 동일 attack_type에 대해 vulnerable/defended 출력이 다름
   - defended에서 닫힌 CGI 경로에 의존하지 않음

### Task 6A. 사용자 소유: 공격 목표 재정의

1. risk
   - 공격 목표가 너무 넓으면 시나리오 품질과 평가 기준이 흔들린다.

2. file/line evidence
   - 현재 생성 요청은 `attack_type` 중심이다.
   - `app/routes/scenario.py:13`
   - 최근 합의는 "권한상승을 기본 목표로 둔다"는 방향이다.

3. change task
   - 공격 목표 입력을 2단계로 분리:
     - 상위 목표: `privilege_escalation`
     - 하위 서브목표: 정찰, 접근, 자격증명, 횡적 이동, 지속성 등
   - 생성기 프롬프트에 "최종 목표는 권한상승"을 명시

4. verification criteria
   - 생성된 시나리오가 단순 정찰에서 끝나지 않고 권한상승 경로를 포함한다.

### Task 6B. 사용자 소유: 모델 백엔드 재평가

1. risk
   - 저품질 Ollama 모델에 고정되면 이후 모든 prompt 개선 효과가 제한된다.

2. file/line evidence
   - 기본 Ollama 호스트/모델이 generator에 고정되어 있다.
   - `app/llm/generator.py:28`
   - `app/llm/generator.py:32`

3. change task
   - 모델 후보군 정의:
     - 로컬 고성능 모델
     - API 기반 모델
   - 평가 기준:
     - step 품질
     - 환경 적합성
     - 지연시간
     - 비용

4. verification criteria
   - 최소 2개 이상 모델 비교 결과 문서화
   - 기본 모델 교체 근거 확보

### Task 6C. 사용자 소유: CAPEC/PoC 기반 RAG 확장

1. risk
   - MITRE ATT&CK 기법명만으로는 실제 공격 단계의 구체성과 유기성이 낮다.

2. file/line evidence
   - 현재 생성기는 ATT&CK lookup과 고정 템플릿 중심이다.
   - `app/llm/generator.py:25`
   - `app/llm/generator.py:114`

3. change task
   - CAPEC/PoC/공격 절차 예시를 retrieval context로 추가
   - 시나리오 생성 시 기법 설명뿐 아니라 절차/전제조건/명령 후보를 같이 주입
   - 단순 매핑을 줄이고, LLM이 절차 연결을 하도록 prompt 개선

4. verification criteria
   - step 간 선후관계가 자연스러워짐
   - command 다양성과 구체성이 증가
   - 환경 facts를 고려한 대체 경로가 포함됨

### Task 7. Safety Guard 정책 테이블 재설계

1. risk
   - 지금처럼 강한 차단만 유지하면 시나리오상 필요한 impact 단계까지 전부 막을 수 있다.
   - 반대로 무분별하게 완화하면 호스트/전역 피해 위험이 커진다.

2. file/line evidence
   - Safety Guard는 현재 `ALLOW / BLOCK / WARN_VM_ONLY` 중심이다.
   - `execution-service/src/common/safety_guard.py:18`
   - 실제 차단 결과는 step을 `BLOCKED`로 만든다.
   - `execution-service/src/orchestrator/execution_orchestrator.py:621`

3. change task
   - SafetyGuard 결과를 확장:
     - `ALLOW`
     - `BLOCK`
     - `WARN_VM_ONLY`
     - 선택적으로 `SIMULATE_IMPACT`
   - 정책 레이어 분리:
     - hard global block
     - scoped victim allow
     - simulate-only impact
   - profile별 허용 범위 추가:
     - vulnerable/defended 차등

4. verification criteria
   - `rm -rf /`는 항상 block
   - victim 내부 지정 경로 삭제/암호화는 정책적으로 허용 가능
   - 대시보드/결과 JSON에 block 또는 simulate 사유가 남음

### Task 8. 실행 결과와 DB/로그 확장

1. risk
   - 결과에 profile/facts가 남지 않으면 비교 실험이 불가능하다.

2. file/line evidence
   - 결과 모델은 현재 scenario/status/steps 중심이다.
   - `shared/models.py:201`

3. change task
   - `ExecutionResult`와 app DB 저장 구조에 추가:
     - `environment_profile`
     - `environment_facts_snapshot`
     - `blocked_count`
     - `simulated_impact_count`
   - 로그 파일에도 위 필드를 저장

4. verification criteria
   - result JSON과 dashboard detail에서 profile 확인 가능
   - 비교 API가 blocked/failure/success 집계를 반환

### Task 9. Dashboard 비교 화면

1. risk
   - 환경 차이를 결과로 못 보여주면 발표 가치가 낮다.

2. file/line evidence
   - 현재 dashboard는 이력/상세/heatmap은 있지만 profile 비교 뷰는 없다.
   - `dashboard/app.py`
   - `dashboard/templates/heatmap.html`

3. change task
   - 신규 route:
     - `/profiles/compare`
   - 비교 항목:
     - profile
     - total steps
     - success/failure/blocked
     - technique coverage
   - 동일 scenario_name 또는 attack_goal 기준 묶음 비교

4. verification criteria
   - 한 화면에서 vulnerable/defended 실행 결과를 비교 가능

### Task 10. doctor / bootstrap / verify

1. risk
   - 환경 준비가 수동이면 개발/데모 비용이 계속 크다.

2. file/line evidence
   - 현재 준비도 체크는 `make vm-readiness` 하나만 사실상 존재한다.
   - `progress/execution-service-roadmap.md:1286`

3. change task
   - 신규:
     - `scripts/env_doctor.py`
     - `scripts/bootstrap_docker.sh`
     - `scripts/bootstrap_vm.sh`
     - `scripts/env_verify.py`
   - `Makefile`에 타깃 추가

4. verification criteria
   - 신규 환경에서 doctor 결과가 actionable해야 함
   - Docker/VM 각각 verify가 성공/실패 이유를 명확히 보여줘야 함

---

## 5. 구현 순서

### Sprint 1

- Task 1: 공통 모델 확장
- Task 2: 환경 프로파일 파일
- Task 3: Docker victim profile overlay
- Task 4: Docker setup API

**Exit criteria**
- Docker vulnerable/defended를 전환할 수 있다.

### Sprint 2

- Task 5: environment facts collector
- Task 6: 생성기 입력/프롬프트 확장
- Task 6A: 공격 목표 재정의
- Task 6B: 모델 백엔드 재평가
- Task 6C: CAPEC/PoC 기반 RAG 확장
- Task 7: Safety Guard 정책 테이블 재설계

**Exit criteria**
- profile별 생성 결과가 달라지고, 영향 범위 정책이 작동한다.

### Sprint 3

- Task 8: 실행 결과/로그 확장
- Task 9: Dashboard 비교 화면
- Task 10: doctor/bootstrap/verify

**Exit criteria**
- profile 비교와 개발자 온보딩 흐름이 닫힌다.

### Sprint 4

- VM 프로파일 적용
- VM facts collector
- VM verify flow

**Exit criteria**
- Docker와 같은 개념이 VM에도 적용된다.

---

## 6. 테스트 전략

### Unit

- profile YAML 로드
- Safety Guard 정책 판정
- generator facts-aware selection
- environment facts normalization

### Integration

- Docker vulnerable/defended setup
- 동일 Playbook profile별 결과 차이
- app generate -> execute -> dashboard 비교

### E2E

- baseline_vulnerable:
  - 성공 위주
- docker_defended:
  - 성공/실패 혼합
- vm_vulnerable:
  - rootkit demo 성공
- vm_defended:
  - 일부 단계 실패 또는 차단

---

## 7. 사용자 착수 순서

사용자가 바로 맡아야 할 순서는 아래가 맞다.

1. `Task 6A` 공격 목표 재정의
2. `Task 6B` 모델 백엔드 재평가
3. `Task 6` environment facts 반영 생성기 인터페이스
4. `Task 6C` CAPEC/PoC 기반 RAG 확장
5. DSL 품질 rubric 문서화

이 순서가 맞는 이유:

- 목표 정의가 먼저 고정돼야 prompt와 평가가 흔들리지 않는다.
- 모델 품질을 먼저 올려야 이후 prompt 개선 효과를 제대로 볼 수 있다.
- facts-aware 인터페이스가 정해져야 Execution 쪽 facts collector와 연결 가능하다.

---

## 8. 작업 전제

1. 기존 Demo 1/2 회귀가 없어야 한다.
2. 기존 E2E smoke는 유지해야 한다.
3. 새로운 profile/facts 기능은 backward compatible default를 가져야 한다.

---

## 9. 다른 Codex를 위한 첫 작업 추천

### 추천 시작점

`Task 1 -> Task 2 -> Task 3 -> Task 4`

이 순서가 맞는 이유:

- 모델과 프로파일 정의가 없으면 이후 작업이 모두 불안정하다.
- Docker가 VM보다 빠르게 검증 가능하다.
- setup API가 profile을 몰라서는 생성기/대시보드까지 연결이 안 된다.

### 첫 구현 범위

1. `EnvironmentProfile` 모델 추가
2. `docker_vulnerable.yaml`, `docker_defended.yaml` 추가
3. victim profile script 분리
4. `POST /api/environments/setup`에 profile 지원

### 첫 검증 목표

- `docker_vulnerable`에서 CGI 성공
- `docker_defended`에서 CGI 실패
- 두 profile 모두 health는 정상

---

## 10. 비범위

- Caldera와의 직접 통합
- 외부 실서비스 공격
- 모든 운영체제 대상 무인 VM 설치
- 호스트 BIOS 설정 자동화

---

## 11. 최종 판단

- 이 계획은 현재 프로젝트 목적과 일치한다.
- 기존 파이프라인을 폐기하지 않고, 환경 적합성 평가 기능을 추가하는 방향이다.
- 구현은 Docker profile부터 시작하는 것이 가장 안전하고 빠르다.
