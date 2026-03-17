# 2026-03-11: 환경 프로파일 + 자동 진단/설치 + 프롬프트 강화 계획

## 1) 기준 문서

- 1순위: `progress/execution-service-roadmap.md`
- 2순위: `docs/plans/2026-02-06-implementation-plan.md`
- 3순위: `docs/plans/2026-02-06-attack-simulator-architecture-design.md`

---

## 2) plan baseline vs current state

### 목표 상태

- baseline:
  - 사용자가 공격 유형을 입력한다.
  - LLM이 환경 정보를 반영해 시나리오를 생성한다.
  - 시나리오가 DSL/Playbook으로 변환된다.
  - Execution Service가 Docker/VM에 맞게 실행한다.
  - 실행 결과가 `success / failure / blocked`로 구분된다.
  - 환경은 항상 동일하게 취약하지 않고, 방어 요소가 섞인 프로파일을 가질 수 있다.
  - 로컬/랩 호스트에서 `doctor/bootstrap/verify` 흐름으로 환경 준비 가능 여부를 자동 판정한다.

### 현재 상태

- current:
  - LLM -> DSL/Playbook -> Docker/VM 실행 파이프라인은 동작한다. `met`
  - VM Executor는 KVM 가능한 호스트에서 정상 동작한다. `met`
  - 환경은 주로 "의도적으로 취약한 단일 프로파일"에 가깝다. `unmet`
  - LLM은 현재 환경의 방어 요소를 반영해 시나리오를 고르지 않는다. `unmet`
  - 환경 준비는 부분 자동화(`make vm-readiness`)만 있고, 설치/진단 경험은 분리되어 있지 않다. `partial`

### 핵심 판단

- 지금 구조는 "파이프라인 검증용"으로는 충분하다.
- 하지만 "항상 성공하는 취약 랩"에 머물면 시뮬레이터의 평가 가치가 제한된다.
- 다음 단계는 "환경 프로파일화 + 환경 인지형 생성 + 자동 진단/설치"다.

---

## 3) 문제 정의

### 3-1. 환경이 너무 고정 취약하다

1. risk
   - 공격 성공이 거의 예정되면, LLM의 시나리오 품질과 실행기의 선택 로직을 제대로 평가하기 어렵다.
   - 결과가 "공격 재연"보다는 "공격 재생"에 가까워진다.

2. file/line evidence
   - victim 컨테이너는 기본적으로 약한 SSH, 패스워드 인증, 민감 파일, CGI 명령 실행 엔드포인트를 고정 탑재한다.
   - `execution-service/docker/victim/Dockerfile:45`
   - `execution-service/docker/victim/Dockerfile:53`
   - `execution-service/docker/victim/Dockerfile:61`
   - `execution-service/docker/victim/Dockerfile:74`
   - 현재 생성기는 `lab_safe`, `vm_safe`, `hybrid_lab` 템플릿을 고정 맵으로 사용한다.
   - `app/llm/generator.py:114`
   - `app/llm/generator.py:189`
   - `app/llm/generator.py:211`

3. change task
   - 환경을 프로파일 단위로 분리한다.
   - 최소 3단계:
     - `baseline_vulnerable`
     - `defended_lab`
     - `evaluation_mixed`
   - 동일한 공격 입력이라도 환경 프로파일에 따라 성공/실패/차단이 달라지게 한다.

4. verification criteria
   - 동일한 Playbook을 `baseline_vulnerable`과 `defended_lab`에서 실행했을 때, step 결과 분포가 달라져야 한다.
   - 결과에는 `success`, `failure`, `blocked`가 혼합되어야 한다.

### 3-2. LLM이 환경 상태를 모른다

1. risk
   - 생성기는 실제 환경의 취약점/방어 요소를 모르고 시나리오를 만든다.
   - 공격이 성공해도 "잘 생성해서 성공한 것"인지 "원래 다 열려 있어서 성공한 것"인지 분리되지 않는다.

2. file/line evidence
   - 생성 API는 현재 `attack_type`, `target_os`, `num_steps`, `generation_profile` 수준만 받는다.
   - `app/routes/scenario.py:13`
   - 생성기는 `generation_profile`에 따른 템플릿 맵만 보고 시나리오를 정규화한다.
   - `app/llm/generator.py:221`
   - `app/llm/generator.py:243`
   - `app/llm/generator.py:320`

3. change task
   - 생성 입력에 `environment_profile`과 `environment_facts`를 추가한다.
   - LLM 프롬프트에 "현재 열려 있는 취약점/방어요소/제약"을 구조화해서 넣는다.
   - 목표는 "무조건 성공"이 아니라 "환경 조건에 맞는 성공 가능한 경로를 찾는 것"으로 바꾼다.

4. verification criteria
   - `defended_lab`에서는 CGI RCE 같은 닫힌 경로를 기본 공격 단계에서 남발하지 않아야 한다.
   - 환경별 생성 결과가 서로 다른 기법/명령을 선택해야 한다.

### 3-3. 환경 준비 자동화가 부족하다

1. risk
   - VM 가능 여부, Docker 준비 여부, Golden Image 존재 여부를 매번 수동 확인하면 온보딩 비용이 크다.
   - "내 노트북에서 되는가" 질문이 반복된다.

2. file/line evidence
   - 현재는 `make vm-readiness`가 준비도 체크만 제공한다.
   - `progress/execution-service-roadmap.md:1286`
   - 환경 API는 setup/delete 수준만 있고, 프로파일 개념과 설치 경험은 없다.
   - `execution-service/src/api/server.py:322`
   - `execution-service/src/api/server.py:347`

3. change task
   - `doctor/bootstrap/verify` 체계를 추가한다.
   - 자동 설치는 "가능한 것만" 수행하고, BIOS/KVM 같은 호스트 한계는 명확히 안내한다.

4. verification criteria
   - `make env-doctor`로 Docker/VM 가능 여부를 한 번에 판정할 수 있어야 한다.
   - `make bootstrap-docker`와 `make bootstrap-vm` 이후 각각 `verify`가 통과해야 한다.

---

## 4) 구현 계획

### Phase A. 환경 프로파일 모델 도입

#### 목적

- "취약한 단일 환경"을 "프로파일 가능한 환경"으로 바꾼다.

#### 작업 항목

1. 공통 환경 모델 추가
   - 후보 파일:
     - `shared/models.py`
     - `execution-service/src/common/config.py`
     - `app/routes/scenario.py`
   - 추가 개념:
     - `environment_profile`
     - `environment_facts`
     - `EnvironmentProfileSummary`

2. 기본 프로파일 3종 정의
   - `baseline_vulnerable`
     - CGI RCE on
     - SSH password auth on
     - directory listing on
     - 민감 파일 접근 쉬움
   - `defended_lab`
     - CGI RCE off
     - root login off
     - password auth 제한
     - 민감 파일 권한 강화
     - 일부 공격만 성공
   - `evaluation_mixed`
     - 일부는 열려 있고 일부는 닫힘
     - 성공/실패/차단이 함께 나오도록 설계

3. 프로파일 정의 파일 추가
   - 후보 경로:
     - `execution-service/config/environment_profiles/`
   - 파일 예:
     - `baseline_vulnerable.yaml`
     - `defended_lab.yaml`
     - `evaluation_mixed.yaml`

#### 검증 기준

- 환경 프로파일 파일이 없거나 깨지면 서버 시작 시 명확한 오류가 나야 한다.
- 기본 프로파일 로드 테스트가 추가되어야 한다.

### Phase B. Docker/VM 환경 빌더 분리

#### 목적

- victim/attacker를 고정 이미지 1개로 쓰지 않고, 프로파일에 따라 설정이 달라지게 한다.

#### 작업 항목

1. Docker victim을 base + profile overlay 구조로 재구성
   - 후보 파일:
     - `execution-service/docker/victim/Dockerfile`
     - `execution-service/docker/victim/entrypoint.sh`
     - 신규 `execution-service/docker/victim/profiles/*.sh`
   - 실행 시점에 profile 스크립트를 적용하도록 변경

2. Docker setup API 확장
   - 후보 파일:
     - `execution-service/src/api/server.py`
     - `execution-service/src/orchestrator/execution_orchestrator.py`
   - `POST /api/environments/setup`가 profile 인자를 받도록 확장

3. VM도 profile-aware provisioning 도입
   - 후보 파일:
     - `execution-service/vm/user-data.yaml`
     - `execution-service/src/vm_executor/vm_pool.py`
     - `execution-service/src/vm_executor/vm_executor.py`
   - cloud-init 또는 overlay 초기화 단계에서 profile별 설정 반영

#### 검증 기준

- `baseline_vulnerable` setup 후 CGI RCE health check가 성공해야 한다.
- `defended_lab` setup 후 같은 CGI 경로가 실패해야 한다.
- VM 프로파일 변경 후 readiness는 유지되어야 한다.

### Phase C. 환경 인지형 LLM 프롬프팅

#### 목적

- LLM이 실제 환경 조건을 반영해 성공 가능성이 있는 공격 경로를 찾도록 만든다.

#### 작업 항목

1. GenerateRequest 확장
   - 후보 파일:
     - `app/routes/scenario.py`
     - `app/llm/generator.py`
   - 추가 필드:
     - `environment_profile`
     - `environment_facts`
     - `attack_goal`
     - `success_bias` 또는 `optimization_target`

2. 프롬프트 템플릿 개편
   - 후보 파일:
     - `app/llm/templates/system_prompt.txt`
     - `app/llm/templates/few_shot_examples.yaml`
   - 새 프롬프트 원칙:
     - "현재 열려 있는 경로를 우선 활용"
     - "닫힌 경로는 대체 경로를 탐색"
     - "환경을 파괴하지 않는 범위의 공격 시뮬레이션"
     - "차단될 가능성이 높은 공격은 제외하거나 별도 명시"

3. 생성기 post-processing 강화
   - 후보 파일:
     - `app/llm/generator.py`
   - profile별 금지/우선 규칙:
     - `defended_lab`에서 닫힌 CGI 의존 step 제거
     - `evaluation_mixed`에서 성공 가능 경로와 차단 가능 경로를 혼합

#### 검증 기준

- 동일한 `attack_type`이라도 profile별 생성 결과가 달라야 한다.
- `defended_lab` 생성 결과는 baseline용 지름길 공격에 덜 의존해야 한다.

### Phase D. 결과 평가 모델 강화

#### 목적

- 시뮬레이션 가치가 "성공 여부만"이 아니라 "환경에 맞는 적응"으로 평가되게 만든다.

#### 작업 항목

1. 실행 결과에 환경 정보 기록
   - 후보 파일:
     - `execution-service/src/orchestrator/execution_orchestrator.py`
     - `execution-service/src/api/server.py`
     - `app/db.py`
   - 저장 항목:
     - profile
     - environment facts snapshot
     - blocked count
     - success rate

2. Dashboard 비교 뷰 추가
   - 후보 파일:
     - `dashboard/app.py`
     - `dashboard/templates/`
   - 같은 시나리오를 여러 profile에서 돌린 결과 비교

3. 평가 지표 추가
   - profile별:
     - success step count
     - blocked count
     - failed count
     - environment fitness score

#### 검증 기준

- 동일 시나리오의 profile별 결과 차이가 UI/API에서 확인 가능해야 한다.
- 단순 success count 외에 blocked/failure 차이가 표시되어야 한다.

### Phase E. 자동 진단/설치 체계

#### 목적

- "내 노트북에서 되는가"를 자동 판정하고, 가능한 범위의 설치를 지원한다.

#### 작업 항목

1. `env-doctor`
   - 후보 파일:
     - 신규 `scripts/env_doctor.py`
     - `Makefile`
   - 체크 항목:
     - OS
     - Docker daemon
     - Docker compose
     - `/dev/kvm`
     - qemu-system-x86_64
     - qemu-img
     - cloud-localds
     - Golden Image
     - host.docker.internal reachability

2. `bootstrap-docker`
   - 후보 파일:
     - 신규 `scripts/bootstrap_docker.sh`
     - `Makefile`
   - 역할:
     - Docker 이미지 빌드
     - attacker/victim warm-up
     - network health check

3. `bootstrap-vm`
   - 후보 파일:
     - 신규 `scripts/bootstrap_vm.sh`
     - `Makefile`
   - 역할:
     - QEMU 관련 패키지 설치 시도
     - Golden Image 다운로드/준비
     - overlay 디렉토리 초기화
   - 단, `/dev/kvm` 부재나 BIOS 비활성은 "안내 후 중단"

4. `env-verify`
   - 후보 파일:
     - 신규 `scripts/env_verify.py`
     - `Makefile`
   - 역할:
     - Docker smoke
     - VM readiness
     - 선택적 quick playbook run

#### 검증 기준

- `make env-doctor`가 actionable한 결과를 출력해야 한다.
- `make bootstrap-docker && make env-verify-docker`가 통과해야 한다.
- KVM 호스트에서는 `make bootstrap-vm && make env-verify-vm`이 통과해야 한다.

---

## 5) 구현 순서

1. Phase A: 환경 프로파일 모델
2. Phase B: Docker 프로파일 적용
3. Phase C: LLM 프롬프트/생성기 환경 인지화
4. Phase D: 결과 모델/대시보드 비교
5. Phase E: doctor/bootstrap/verify
6. VM 프로파일 반영은 Docker 프로파일 안정화 후 진행

이 순서가 맞는 이유:

- VM보다 Docker가 피드백 루프가 빠르다.
- 먼저 Docker에서 `baseline_vulnerable` vs `defended_lab` 차이를 증명해야 한다.
- 그 다음에 같은 개념을 VM으로 확장해야 비용이 낮다.

---

## 6) 다른 Codex를 위한 바로 실행 가능한 작업 단위

### Task 1. 환경 프로파일 스키마 추가

- 대상:
  - `shared/models.py`
  - `app/routes/scenario.py`
  - `execution-service/src/api/server.py`
- 완료 기준:
  - profile 이름과 facts를 JSON으로 주고받을 수 있음
  - 기본값은 `baseline_vulnerable`

### Task 2. Docker victim profile 적용

- 대상:
  - `execution-service/docker/victim/Dockerfile`
  - `execution-service/docker/victim/entrypoint.sh`
  - 신규 `execution-service/docker/victim/profiles/`
- 완료 기준:
  - 동일 이미지로 2개 이상의 보안 posture를 만들 수 있음

### Task 3. environment setup API 확장

- 대상:
  - `execution-service/src/api/server.py`
  - `execution-service/src/orchestrator/execution_orchestrator.py`
- 완료 기준:
  - `POST /api/environments/setup`에서 profile 지정 가능
  - `GET /api/environments`에서 현재 profile 확인 가능

### Task 4. LLM 프롬프트 환경 인지화

- 대상:
  - `app/llm/generator.py`
  - `app/llm/templates/system_prompt.txt`
  - `app/llm/templates/few_shot_examples.yaml`
- 완료 기준:
  - profile별 생성 결과가 달라짐

### Task 5. doctor/bootstrap/verify 추가

- 대상:
  - `scripts/env_doctor.py`
  - `scripts/bootstrap_docker.sh`
  - `scripts/bootstrap_vm.sh`
  - `scripts/env_verify.py`
  - `Makefile`
- 완료 기준:
  - 다른 개발자가 1~2개 명령으로 자신의 환경 가능 여부를 판단할 수 있음

---

## 7) 성공 기준

### 최소 성공 기준

- `baseline_vulnerable`에서 현재 Demo 1 경로가 성공한다.
- `defended_lab`에서 동일 경로의 일부 step이 실패하거나 차단된다.
- LLM이 `defended_lab`에서 다른 공격 경로를 생성한다.
- Docker/VM 가능 여부를 자동으로 진단할 수 있다.

### 확장 성공 기준

- 동일 공격 입력에 대해 profile별 성공률 비교가 가능하다.
- Dashboard에서 profile별 결과 비교가 가능하다.
- `evaluation_mixed`에서 success/failure/blocked가 모두 의미 있게 나타난다.

---

## 8) 비범위

- 실제 외부 네트워크 침투
- Caldera/C2 스타일 full agent orchestration
- 모든 OS에 대한 완전 자동 VM 설치
- BIOS/UEFI virtualization 설정 자동화

이 항목들은 16주 범위를 넘거나, 호스트 제약 때문에 완전 자동화가 불가능하다.

---

## 9) 최종 판단

- 이 계획은 현재 로드맵과 충돌하지 않는다.
- 오히려 Phase 5의 "데모/평가 가치"를 강화하는 방향이다.
- 구현 우선순위는 `Docker profile -> LLM 환경 인지화 -> doctor/bootstrap -> VM profile 확장`이 가장 합당하다.
