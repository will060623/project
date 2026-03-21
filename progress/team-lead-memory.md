# Team Lead Memory (Persistent)

> Created: 2026-02-26
> Purpose: 다음 세션에서도 동일한 관리 기준과 우선순위를 유지하기 위한 고정 메모

---

## 1. Canonical Plan Sources

우선순위 기준 문서:

1. `progress/execution-service-roadmap.md` (최신 실행 로드맵, 운영 기준)
2. `docs/plans/2026-02-06-implementation-plan.md` (초기 구현 단계 계획)
3. `docs/plans/2026-02-06-attack-simulator-architecture-design.md` (상위 아키텍처/인터페이스 기준)

충돌 시 판단 규칙:

- 최신 날짜 문서 우선
- 실행 상세와 완료 기준은 `execution-service-roadmap.md` 우선
- 아키텍처 문서는 원칙/인터페이스 확인 용도로 사용

---

## 2. Project Snapshot

- 프로젝트: LLM 기반 공격 재연 시뮬레이터 (16주)
- 구조: 3 서비스
  - Core Service: ATT&CK 수집/생성/변환
  - Execution Service: Docker/VM 하이브리드 실행
  - Dashboard: 실행 이력/결과 시각화
- 핵심 축:
  - Safety Guard
  - Docker/VM 격리
  - SSE 로그 스트리밍
  - E2E 파이프라인(Core -> Execution -> Dashboard)

---

## 3. Team Lead Priority (Execution Service 중심)

현재 관리 우선순위:

1. Phase 5 마감 — 기술 보고서 + 시연 영상 + 문서 상태 정합성
2. Upstream 동기화 유지 — `sync/upstream-phase5-bridge` 기준 merge 경로 관리
3. 다음 확장 마일스톤 준비 — Juice Shop BAC 확장, 환경 프로파일 고도화

핵심 미해결 리스크(지속 추적):

- VM 동시성/충돌 회귀 방어선
- 네트워크 격리 검증 자동화(설정 확인이 아닌 테스트 보장)
- SSE 이벤트 계약(status/step/done/timeout/error) 테스트 고정
- `docker-compose` v1 `ContainerConfig` recreate 버그 대응 유지
- VS Code/WSL에서는 ad-hoc live 검증 금지, safe runner만 사용

---

## 4. Definition of Done Checkpoints

### Phase 2 (Week 7 — VM Executor)
- `/dev/kvm` 접근 가능
- QEMU 부팅 < 15초 + SSH 접속
- `insmod hello.ko` 시연
- VMExecutor `execute_step()` 결과 반환
- Orchestrator VM 라우팅 동작
- VM 전용 Playbook 실행 성공

### Phase 3 (Week 9 — Core 연동)
- Core Playbook 형식 호환성 또는 어댑터
- OpenAPI 스펙 전달
- 에러 응답 상세화

### Phase 4 (Week 12 — Dashboard)
- 실행 이력/상세 조회
- SSE 실시간 로그 연동
- ATT&CK 히트맵 표시

### Phase 5 (Week 16 — 통합)
- E2E 파이프라인 동작
- 데모 시나리오 3개 검증
- 보고서/영상 완료

### 2026-03-21 운영 기준선
- `make phase5-gate` 통과 상태를 현재 코드 기준선으로 본다.
- `make juice-shop-live-safe`, `make vm-live-safe`, `make ransomware-live-safe`는 ad-hoc 검증 대신 공식 live runner로 사용한다.
- Phase 5에서 코드/게이트 기준으로 남은 공식 미완료는 `기술 보고서`와 `시연 영상`이다.
- `upstream/develop` direct push는 하지 않고, `sync/upstream-phase5-bridge` 브랜치로 merge 경로를 유지한다.

---

## 5. Operating Rules for Future Sessions

- 테스트 수량보다 "핵심 결함 회귀 방어선"을 우선 평가한다.
- 판단 시 반드시 "계획서 기준 대비 충족/미충족"으로 설명한다.
- 변경 제안은 다음 형식으로 제시한다:
  1. 리스크
  2. 근거 파일/라인
  3. 수정 작업
  4. 검증 기준
- 불확실한 상태에서는 실행보다 문서-코드-테스트 추적성부터 확인한다.

---

## 6. Note

이 파일은 팀장 관점의 세션 고정 메모다.
새로운 로드맵/의사결정 문서가 생기면 본 파일을 먼저 업데이트하고 작업 판단에 반영한다.
