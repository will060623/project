# Execution Service 테스트 커버리지 갭 분석

> 작성일: 2026-02-25
> 수정일: 2026-02-26 (코드 실증 검증 결과 반영)
> 분석 방식: 계획서/코드/테스트 정적 대조 + 코드 전수 검색으로 주장 검증 완료.

---

## 1) 분석 목적

계획서 기준으로 **회귀 방어선이 부족한 영역**을 식별한다.
"테스트가 통과하는가?"가 아니라 "핵심 결함이 발생했을 때 잡아낼 테스트가 있는가?"를 본다.

평가 기준:
1. 계획서의 완료 기준/리스크가 테스트에 추적 가능한가
2. 핵심 결함 시나리오가 직접 검증되는가
3. SSE 계약(이벤트 타입/종료 조건)이 테스트로 고정되는가

---

## 2) 내가 사용한 분석 절차

### Step A. 기준선 추출 (계획서/로드맵)

- VM 테스트 매트릭스/완료 기준 확인  
  - [execution-service-roadmap.md:297](/home/v4nity/attack-simulator/progress/execution-service-roadmap.md:297)  
  - [execution-service-roadmap.md:515](/home/v4nity/attack-simulator/progress/execution-service-roadmap.md:515)
- SSE 완료 기준 확인  
  - [execution-service-roadmap.md:525](/home/v4nity/attack-simulator/progress/execution-service-roadmap.md:525)
- 아키텍처상 네트워크 격리 요구 확인  
  - [2026-02-06-attack-simulator-architecture-design.md:1381](/home/v4nity/attack-simulator/docs/plans/2026-02-06-attack-simulator-architecture-design.md:1381)

### Step B. 실제 구현 확인 (리스크 발생 가능 지점)

- SSE 서버 동작 계약 확인(`error/step/status/done/timeout`)  
  - [server.py:208](/home/v4nity/attack-simulator/execution-service/src/api/server.py:208)  
  - [server.py:223](/home/v4nity/attack-simulator/execution-service/src/api/server.py:223)  
  - [server.py:246](/home/v4nity/attack-simulator/execution-service/src/api/server.py:246)  
  - [server.py:250](/home/v4nity/attack-simulator/execution-service/src/api/server.py:250)  
  - [server.py:255](/home/v4nity/attack-simulator/execution-service/src/api/server.py:255)
- VM 공유 상태/동시성 민감 지점 확인  
  - [vm_executor.py:61](/home/v4nity/attack-simulator/execution-service/src/vm_executor/vm_executor.py:61)  
  - [vm_executor.py:62](/home/v4nity/attack-simulator/execution-service/src/vm_executor/vm_executor.py:62)  
  - [vm_executor.py:30](/home/v4nity/attack-simulator/execution-service/src/vm_executor/vm_executor.py:30)  
  - [execution_orchestrator.py:182](/home/v4nity/attack-simulator/execution-service/src/orchestrator/execution_orchestrator.py:182)
- Docker 네트워크 격리 구성 확인  
  - [docker-compose.yml:115](/home/v4nity/attack-simulator/execution-service/docker/docker-compose.yml:115)

### Step C. 테스트 스위트 대조 (실제 커버 여부)

- SSE API 테스트 범위 확인  
  - [test_api_server.py:208](/home/v4nity/attack-simulator/execution-service/tests/unit/test_api_server.py:208)  
  - [test_api_server.py:218](/home/v4nity/attack-simulator/execution-service/tests/unit/test_api_server.py:218)
- VM 유닛 테스트 범위 확인  
  - [test_vm_executor.py:30](/home/v4nity/attack-simulator/execution-service/tests/unit/test_vm_executor.py:30)
- 오케스트레이터 동시성 테스트가 Docker 중심인지 확인  
  - [test_orchestrator_threading.py:69](/home/v4nity/attack-simulator/execution-service/tests/unit/test_orchestrator_threading.py:69)
- 통합 테스트에서 네트워크 격리 검증 부재 확인  
  - [test_docker_integration.py:43](/home/v4nity/attack-simulator/execution-service/tests/integration/test_docker_integration.py:43)

---

## 3) 식별된 갭 (2026-02-26 코드 전수 검색으로 재확인)

### 갭 1. VM 동시 충돌 — 회귀 방어선 없음

**현상**:
- `test_vm_executor.py`는 단일 VM 시작/정지/overlay/SSH/execute_step만 검증
- `test_orchestrator_threading.py`의 20개+ 동시성 테스트는 **전부 DockerExecutor 패치**
- VM 관련 concurrent/threading/parallel 검색 결과: **0건**

**실제 리스크**:
- 동시 VM 요청 시 `_acquire_vm_env` / `_release_vm_env` 간의 상태 간섭
- `_active_vm_executions` 카운터(int)의 동시 증감 정합성
- `_vm_env_lock`(RLock)이 `start_environment` 중복 호출을 실제로 직렬화하는지

**검증 증거**: test_orchestrator_threading.py에서 `VMExecutor` 패치는 test_vm_executor.py의 `TestOrchestratorVMRouting`에만 존재하며, 이는 직렬 라우팅 테스트.

### 갭 2. 네트워크 격리 — 설정만 있고 검증 없음

**현상**:
- `docker-compose.yml`에 `internal: true` 설정 존재
- 전체 테스트 파일에서 egress/external/internet/outbound/8.8.8.8 검색 결과: **0건**
- test_docker_integration.py는 내부 통신(10.10.0.2 ↔ 10.10.0.3) 성공만 검증

**실제 리스크**:
- compose 파일 수정/리팩토링 시 `internal: true`가 실수로 제거되어도 테스트가 잡지 못함
- 공격 도구가 외부로 데이터를 유출하는 시나리오를 사전에 차단할 수 없음

### 갭 3. SSE 이벤트 계약 — 5개 중 2개만 커버

**구현된 이벤트 vs 테스트 커버**:

| 이벤트 | server.py | 테스트 | 커버 시나리오 |
|--------|-----------|--------|--------------|
| `error` | L224 | ✅ | not_found 1건만 |
| `step` | L240 | ✅ | completed 1건만 |
| `status` | L246 | ❌ | — |
| `done` | L250 | ✅ | completed 1건만 |
| `timeout` | L255 | ❌ | — |

**미검증**: status 이벤트, timeout 이벤트, cancel 시 시퀀스, 이벤트 순서(step→status→done)

---

## 4) 우선순위 액션 (구체적 시나리오 포함)

### P0. SSE 이벤트 계약 테스트 (Unit, 빠름)

test_api_server.py에 추가할 테스트 시나리오:
- `test_stream_loop_timeout` — 스트림 루프 600회(10분) 소진 시 `event: timeout` 수신 확인 (실행 타임아웃이 아닌 SSE 폴링 루프 만료)
- `test_stream_logs_cancelled` — cancel 후 스트림이 종료되는지 확인
- `test_stream_logs_status_event` — RUNNING 상태에서 `event: status` 수신 확인
- `test_stream_event_sequence` — step → status → done 순서가 보장되는지

Dashboard 연동 전에 계약이 깨지면 디버깅 비용이 급증하므로 **최우선**.

### P1. VM 상태 간섭 방지 테스트 (Unit, mock 기반)

test_orchestrator_threading.py에 추가 (동시성 보호가 오케스트레이터에 있으므로):
- `test_concurrent_vm_acquire_no_double_start` — 동시 `_acquire_vm_env` 호출 시 `start_environment` 1회만 호출
- `test_vm_ref_count_consistency` — 동시 acquire/release 후 `_active_vm_executions` 카운터 정확성
- `test_vm_acquire_failure_rollback` — `start_environment` 실패 시 카운터 원복
- `test_vm_sequential_no_state_interference` — 순차 VM 실행 간 상태 간섭 없음

VMExecutor 자체는 고정 포트(2222)로 동시 VM 불가 — 오케스트레이터의 `_vm_env_lock`이 직렬화 담당.

### P2. 네트워크 격리 통합 테스트 (Integration, Docker 필요)

test_docker_integration.py에 추가:
- `test_egress_blocked` — attacker 컨테이너에서 `curl -m 3 http://8.8.8.8` 실행, exit code != 0 assert
- `test_dns_blocked` — `nslookup google.com` 실패 assert

Docker 환경 의존이라 CI에서 돌리기 어려울 수 있으나, 로컬 통합 테스트로는 필수.

---

## 5) 갭 해소 기준

| 갭 | 해소 조건 | 대상 파일 |
|----|-----------|-----------|
| SSE 계약 | status/timeout/cancel 이벤트 + 순서 검증 테스트 존재 | test_api_server.py |
| VM 동시성 | _acquire/_release 락 직렬화 + 카운터 정합성 검증 | test_orchestrator_threading.py |
| 네트워크 격리 | 외부 egress 차단을 실패 조건으로 assert | test_docker_integration.py |

