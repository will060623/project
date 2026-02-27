# 2026-02-26: Execution Service Phase 상태 재판정 + 다음 실행 계획

## 1) 기준 문서

- 1순위: `progress/execution-service-roadmap.md`
- 2순위: `docs/plans/2026-02-06-implementation-plan.md`
- 3순위: `docs/plans/2026-02-06-attack-simulator-architecture-design.md`

---

## 2) plan baseline vs current state

### Phase 2 (Week 5-7, VM Executor)

- baseline:
  - `/dev/kvm` 접근 가능
  - QEMU 부팅 < 15초 + SSH 접속
  - `insmod hello.ko` 시연
- current:
  - `make vm-readiness` 통과 (`execution-service/scripts/check_vm_week7_readiness.sh`)
  - 실환경 증적 수집 스크립트/산출물 확보 (`execution-service/scripts/collect_vm_week7_evidence.sh`)
  - 최신 증적: `execution-service/data/evidence/week7/week7-20260226T074016Z-summary.json`
    - `boot_seconds: 9`, `boot_lt_15s: true`
    - `ssh_ready: true`
    - `insmod_hello_ko: true`
- 판정: `met`

### Phase 3 (Week 8-9, Core 통합 준비)

- baseline:
  - Core Playbook 형식 호환/어댑터
  - OpenAPI 스펙 전달
  - 에러 응답 상세화
  - 실행 이력 API 보강
- current:
  - 에러 응답 상세화: 완료
  - 실행 이력 API 보강: 완료 (`GET /api/executions`, pagination + status filter)
  - OpenAPI 전달 산출물: 완료 (export script + JSON 파일)
  - Core 호환성: 완료 (legacy `scenario_name`, root 옵션/모드 어댑터)
  - Core mock payload 3종 회귀 테스트: 완료 (`execution-service/tests/unit/test_core_compat.py`)
- 판정: `met`

---

## 3) 이번 턴에서 반영된 작업

1. API 응답 개선
   - `GET /api/executions` 추가
   - 422 유효성 에러를 필드 단위 구조로 반환
2. Core Playbook 호환 어댑터
   - `scenario_name -> scenario`
   - 루트 `timeout/cleanup -> options`
   - 루트 `execution_mode(docker_only/vm_only) -> step.execution_mode`
3. OpenAPI 전달 파이프라인
   - `execution-service/scripts/export_openapi.py` 추가
   - `make openapi-exec` 타깃 추가
   - 산출물: `execution-service/data/openapi/execution-service-openapi.json`
4. Core mock payload 3종 회귀 테스트 고정
   - `execution-service/tests/unit/test_core_compat.py` 추가 (legacy/modern/mixed)
   - legacy `execution_mode + steps` 누락 버그 수정 (`shared/models.py`)
   - 검증: `python3 -m pytest execution-service/tests/unit/test_core_compat.py execution-service/tests/unit/test_api_server.py -q`

---

## 4) 다음 실행 계획 (즉시 착수 순서)

1. VM 전용 Playbook(T1014) 작성 + 실환경 실행 증적 수집
   - Phase 2 체크리스트의 마지막 미완료 항목 해소
2. Dashboard Phase 4 착수
   - `GET /api/playbooks`, `POST /api/playbooks/{filename}/execute` 구현
3. Phase 4 UI 최소 골격
   - 실행 목록/상세 + SSE 스트림 표시

---

## 5) 착수 결과 (이번 턴 반영)

- 1번 항목 완료:
  - `execution-service/scripts/check_vm_week7_readiness.sh` 추가
  - `make vm-readiness` 타깃 추가
  - 실행 결과: `READY (Week 7 실환경 점검 통과)`
- 2번 항목 완료:
  - `execution-service/scripts/collect_vm_week7_evidence.sh` 추가
  - `make vm-evidence` 타깃 추가
  - 최신 증적 결과: `week7-20260226T074016Z-summary.json`에서 `overall_pass: true`
- 3번 항목 완료:
  - Core mock payload 3종 회귀 테스트 고정 (`test_core_compat.py`)
  - legacy `execution_mode + steps` 매핑 누락 회귀 방지
