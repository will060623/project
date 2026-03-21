# Execution Service 로드맵 — C(최동진) 남은 작업 계획

> 작성일: 2026-02-23
> 반복 검증: Ralph-loop iteration 8+ (자기 충족 가이드 목표)
> Phase 통합: 2026-02-26 — 초기 계획(Phase 1-9)과 로드맵(A-E)을 Phase 1~5로 일원화
> 상태: 2026-03-21 코드/게이트 기준 갱신
> **이 문서의 목표:** 개발자가 이 문서만 읽고 Execution Service를 설계·구현·검증할 수 있어야 한다.

## 목차

- [0. 현황 분석](#0-현황-분석) — 타임라인, 완성/미완성 목록, 리소스 버짓
- [1. Phase 1: 품질 마무리 + 결과 영속화](#1-phase-1-품질-마무리--결과-영속화-week-4) — DONE
- [2. Phase 2: VM Executor](#2-phase-2-vm-executor-week-5-7) — Golden Image 빌드, VMExecutor 구현, 테스트 매트릭스
- [3. Phase 3: Core Service 통합](#3-phase-3-core-service-통합-준비-week-8-9) — 어댑터, OpenAPI, 에러 응답
- [4. Phase 4: Dashboard](#4-phase-4-dashboard-week-10-12) — Flask 앱, 템플릿, SSE, 히트맵
- [5. Phase 5: 통합 + 데모](#5-phase-5-통합--데모-week-13-16) — E2E 테스트, 데모 시나리오 3종, 보고서
- [6. 리스크 관리](#6-리스크-관리)
- [7. 판단 근거 기록](#7-판단-근거-기록) — 구현하지 않은 것과 이유, VM 선택 근거
  - [Docker 네트워크 설계](#docker-네트워크-설계-dockerdocker-composeyml)
  - [설계 상수 선택 근거 (ADR)](#설계-상수-선택-근거-adr-architecture-decision-records)
  - [모듈 간 데이터 흐름](#모듈-간-데이터-흐름-execution-요청-1건의-전체-경로)
  - [모듈 인터페이스 상세](#orchestrator-동시성-모델-중요) — Orchestrator, DockerExecutor, VMExecutor, SafetyGuard
  - [에러 처리 시나리오](#에러-처리-시나리오-총정리)
  - [확장 가이드](#확장-가이드-새-기능-추가-방법)
  - [테스트 인프라스트럭처](#테스트-인프라스트럭처)
- [8. 주차별 체크리스트](#8-주차별-체크리스트-자기-검증용)
- [9. 즉시 시작 가이드](#9-다음-개발자를-위한-즉시-시작-가이드) — 환경 세팅, 파일 맵, 우선순위, API 예시, 모델, 워크스루, 트러블슈팅

### Phase 매핑 (초기 계획 → 통합 체계)

| 통합 Phase | 구 로드맵 | 구 초기계획 (해당분) | Week | 상태 |
|-----------|----------|-------------------|------|------|
| Phase 1 | A | 4,5,6 | 4 | DONE |
| Phase 2 | B | — | 5-7 | Met |
| Phase 3 | C | — | 8-9 | Met (Execution scope) |
| Phase 4 | D | — | 10-12 | Met |
| Phase 5 | E | 8,9 | 13-16 | Partial (코드/게이트 완료, 보고서/영상 미완료) |

> 초기 계획 Phase 2(Collector), 3(Converter), 7(CLI)는 Core Service 담당(김가경, 김민석)이므로 이 로드맵에 포함하지 않는다.

**Phase 의존성:**
```
Phase 1 (Week 4) ─── 독립 (즉시 시작 가능)
  ├─ 1-1: 결과 영속화 ──────────────┐
  ├─ 1-3: Playbook v3.1             │
  └─ 1-4: git commit                │
                                    ▼
Phase 2 (Week 5-7) ── 독립      Phase 4 (Week 10-12)
  └─ VM Executor ──────────────► 4-3: VM 결과 표시
                                4-1~5: Dashboard
                                    ▲
Phase 3 (Week 8-9) ── Core 의존  │
  └─ Core 통합 ─────────────────┘
                                    │
Phase 5 (Week 13-16) ◄─────────────┘
  └─ E2E + 데모 + 보고서
```
- 1-1 (결과 저장) → Phase 4 (Dashboard가 데이터 조회)
- Phase 2 (VM Executor) → Phase 4 (VM 결과 표시), Phase 5 (데모 시나리오 2)
- Phase 3 (Core 통합) → Phase 4 (Playbook 목록), Phase 5 (E2E 파이프라인)
- Phase 1, 2는 **독립적으로 병행 가능** (실제로는 Phase 1을 먼저 완료)

---

## 0. 현황 분석

### 타임라인

- **프로젝트 전체:** 16주 (2/2 ~ 5/24)
- **현재:** Week 4 시작 (2/23)
- **C의 Docker 파트:** 완성 (원래 계획 대비 10주 선행)
- **남은 기간:** 13주

| 구간 | 기간 | 계획서 목표 | C의 작업 |
|------|------|------------|---------|
| Week 4 | 2/23 ~ 3/1 | 기반 구축 | 품질 마무리 + 결과 영속화 |
| Week 5-7 | 3/2 ~ 3/22 | LLM 시나리오 생성 (A+B) | **VM Executor 구현** |
| Week 8-9 | 3/23 ~ 4/5 | | Core Service 통합 준비 |
| Week 10-12 | 4/6 ~ 4/26 | DSL/Playbook (A+B) | **Dashboard 기여** |
| Week 13-16 | 4/27 ~ 5/24 | 시뮬레이터 통합 | E2E 통합 + 데모 + 보고서 |

### 완성된 것 (2026-02-26 코드 대조 검증)

| 모듈 | 파일 | 줄 수 | 테스트 수 |
|------|------|-------|----------|
| Docker Executor | `src/docker_executor/docker_executor.py` | 242줄 | 10 unit + 16 integ |
| Safety Guard | `src/common/safety_guard.py` | 1,185줄 | 27 unit + 542 bypass = **569** |
| Orchestrator | `src/orchestrator/execution_orchestrator.py` | 777줄 | 18 base + 40 threading + 29 template = **87** |
| API Server (FastAPI) | `src/api/server.py` | 504줄, **12** 엔드포인트 | **51** unit |
| VM Executor | `src/vm_executor/vm_executor.py` | 514줄 | **47** unit (mock 기반) |
| VM Pool | `src/vm_executor/vm_pool.py` | ~190줄 | (vm_executor 테스트에 포함) |
| 템플릿 변수 시스템 | `src/common/template_resolver.py`, `config.py` | — | 29 테스트 |
| 출력 검증 (expected_output) | orchestrator 내장 | — | (orchestrator 테스트에 포함) |
| Docker 환경 | `docker/` (attacker/victim + CGI + C2) | — | 빌드/검증 완료 |
| Playbook 가이드 | `docs/playbook-variable-guide.md` | — | 작성 완료 |
| 실행 결과 영속 저장 | orchestrator 내장 (`data/logs/{exec_id}.json`) | — | Phase 1에서 완료 |
| Core 호환 어댑터 | `shared/models.py` (validator) | — | 3 테스트 (`test_core_compat.py`) |
| OpenAPI 익스포트 | `scripts/export_openapi.py` → `data/openapi/` | — | 산출물 있음 |
| **합계** | | | **806 unit + 16 integration = 822** |

> 줄 수·테스트 수는 2026-02-26 실측. `rg -n 'def test_' tests/unit tests/integration -g '*.py'` 기준.

### 미완성 (2026-02-26 기준)

| 항목 | 실현 가능성 | 비고 |
|------|------------|------|
| **VM 전용 Playbook(T1014) 실환경 실행 증적** | 높음 | readiness + QEMU/SSH/insmod 증적은 확보됨, Playbook 단위 증적만 남음 |
| Dashboard | 높음 | Flask + 커스텀 CSS, 부분 구현 완료 (히트맵·에러·테스트 미구현) |
| Core Service 통합 (실 연동) | **Core API 의존** | 어댑터·OpenAPI는 완료, 실 Core API가 없어 mock 기반 |
| E2E 파이프라인 | Core + Dashboard 의존 | Phase 5에서 수행 |

### 리소스 버짓 (2026-02-23 실측)

| 항목 | 수치 | 비고 |
|------|------|------|
| RAM 총량 | 7.6 GiB | WSL2 기본 할당 |
| RAM 가용 | 6.3 GiB | Docker 미실행 시 |
| CPU | 16 vCPU (vmx) | KVM 가속 가능 |
| 디스크 가용 | 942 GB | 충분 |
| /dev/kvm | **존재** | crw-rw---- root:kvm |
| kvm 그룹 멤버십 | **등록 완료** | `make vm-readiness` 통과 (2026-02-26) |
| QEMU | **설치 완료** | `qemu-system-x86_64`, `qemu-img`, `cloud-localds` 확인됨 |

**동시 실행 시 메모리 예산:**

| 구성 요소 | 메모리 | 비고 |
|-----------|--------|------|
| WSL2 기본 | ~500 MB | 커널 + systemd |
| Docker 데몬 | ~200 MB | dockerd + containerd |
| Attacker 컨테이너 | 512 MB (상한) | docker-compose limit |
| Victim 컨테이너 | 512 MB (상한) | docker-compose limit |
| QEMU VM | 512 MB | `-m 512` 설정 |
| QEMU 프로세스 오버헤드 | ~100 MB | 장치 에뮬레이션 |
| Python (Execution Service) | ~100 MB | FastAPI + 라이브러리 |
| Python (Dashboard) | ~50 MB | Flask |
| **합계** | **~2.5 GB** | 가용 6.3 GB 대비 40% |
| **여유** | **~3.8 GB** | OS 버퍼/캐시용 충분 |

> Docker + VM 동시 실행도 메모리 문제 없음. `.wslconfig` 수정 불필요.

### 비판적 검증 5가지 문제 — 최종 판단

5가지 모두 **Execution Service 코드 수정이 필요하지 않다.**

| # | 문제 | 판단 |
|---|------|------|
| 1 | 멱등성 위장 | Playbook 작성 규칙 (가이드 완료) |
| 2 | 느슨한 패턴 | Playbook 작성 규칙 (가이드 완료) |
| 3 | 검증 순서 | Playbook step 순서 조정 |
| 4 | 불완전 흔적 삭제 | Playbook cleanup step 추가 |
| 5 | docker exec 직접 실행 | 업계 표준 방식, 아키텍처 결정 (아래 상세) |

**문제 #5 최종 분석:** Atomic Red Team, MITRE Caldera, Infection Monkey 등 모든 주요 공격 시뮬레이터가 에이전트 기반 직접 실행을 사용한다. docker exec는 이 모델의 Docker 버전이다. C2 체인 라우팅은 16주 학부연구 범위를 초과하며, step_dependency 같은 추가 기능도 업계 도구에 존재하지 않으므로 구현하지 않는다. 기술 보고서에 "시뮬레이션 범위와 한계" 섹션으로 명시한다.

---

## 1. Phase 1: 품질 마무리 + 결과 영속화 (Week 4)

**기간:** 2/23 ~ 3/1
**목표:** 잔여 이슈 정리, Dashboard용 데이터 저장소 구축

| ID | 작업 | 구체적 내용 | 산출물 | 예상 시간 |
|----|------|------------|--------|----------|
| 1-1 | 실행 결과 JSON 저장 | `_execute_inner()` 완료 시 `result.model_dump_json()`을 `data/logs/{exec_id}.json`에 저장. `GET /api/logs/{exec_id}`에서 파일 기반 조회 추가. | 코드 + 테스트 | 3시간 |
| ~~1-2~~ | ~~통합 테스트 수정~~ | ~~`test_sleep_timeout` 실패~~ → **해결됨** (2026-02-24 재확인: 14/14 통과). 타이밍 의존 일시적 실패였음. | ~~테스트 그린~~ | ~~1시간~~ |
| 1-3 | Playbook v3.1 | 비판적 검증 5가지 반영 (아래 상세) | YAML 파일 | 2시간 |
| 1-4 | git commit + progress 기록 | 미커밋 변경사항 정리 (아래 상세) | 커밋 + 문서 | 1시간 |

**1-4 커밋 내역:**

> Phase 1 작업은 2026-02-24에 5개 논리적 커밋으로 완료됨.
> 아래는 Phase 1 이후 발생한 **현재 미커밋 변경사항** (2026-02-26 `git status` 기준).

수정 파일 (15개, +738줄 / -124줄):
- `CLAUDE.md` — Phase 통합 체계 반영
- `Makefile` — `openapi-exec`, `vm-readiness` 타깃 추가
- `docs/plans/2026-02-06-implementation-plan.md` — Superseded 헤더
- `docs/team-environment-guide.md` — Phase 번호 갱신
- `execution-service/src/api/server.py` — `/api/executions` 페이지네이션, 422 상세 에러, SSE 개선 (+85줄)
- `execution-service/src/common/safety_guard.py` — 간접 실행 패턴 탐지 (+46줄)
- `execution-service/src/orchestrator/execution_orchestrator.py` — VM 참조 카운팅, Core 어댑터 (+28줄)
- `execution-service/src/vm_executor/vm_executor.py` — restrict=on 네트워크 격리 (+4줄)
- `execution-service/src/vm_executor/vm_pool.py` — overlay 경로 검증 (+5줄)
- `execution-service/tests/unit/test_api_server.py` — SSE 계약 + Core 호환 + 입력 제한 테스트 (+184줄)
- `execution-service/tests/unit/test_orchestrator_threading.py` — VM 동시성 테스트 (+131줄)
- `execution-service/tests/unit/test_safety_guard_bypass.py` — eval 패턴 (+27줄)
- `execution-service/tests/unit/test_vm_executor.py` — VM 라우팅·Safety Guard VM 테스트 (+39줄)
- `progress/execution-service-roadmap.md` — 이 문서 (Phase 통합 + 수치 교정)
- `shared/models.py` — Core 호환 validator, ExecutionOptions 모델 (+64줄)

새 파일 (6개):
- `AGENTS.md` — AI 에이전트 세션 규칙
- `execution-service/REVIEW.md` — 코드 리뷰 결과 (15건, 4 critical)
- `execution-service/scripts/export_openapi.py` — OpenAPI JSON 익스포트
- `execution-service/scripts/check_vm_week7_readiness.sh` — VM 준비도 점검
- `execution-service/data/openapi/execution-service-openapi.json` — OpenAPI 산출물
- `progress/2026-02-26_execution-phase-status-and-next-plan.md` — Phase 상태 재판정
- `progress/team-lead-memory.md` — 팀장 고정 메모

**1-3 Playbook v3.1 구체적 변경 사항:**

| 문제 | v3 현재 | v3.1 수정 |
|------|---------|-----------|
| Step 7 멱등성 위장 | `pkill rsyslogd && echo 'RSYSLOG_STOPPED' \|\| ... echo 'RSYSLOG_NOT_RUNNING'` — 두 번째 실행에서도 SUCCESS | `pgrep rsyslogd && pkill rsyslogd && echo 'RSYSLOG_STOPPED'` — rsyslog가 없으면 exit 1 → FAILED (정직) |
| Step 7 expected_output | `RSYSLOG_STOPPED\|RSYSLOG_NOT_RUNNING` (둘 다 매칭) | `RSYSLOG_STOPPED` (실제 kill 성공만 인정) |
| Step 2 느슨한 패턴 | `Linux` (너무 포괄적) | `Linux.*Ubuntu` (OS 종류까지 확인) |
| Step 5 느슨한 패턴 | `root` (어디서든 매칭) | `root\\s+.*\\d+:\\d+` (ps aux 형식 매칭) |
| Step 10→12 검증 순서 | Step 10에서 archive 생성, Step 12에서 즉시 삭제 | Step 10.5 추가: `unzip -l {{LOOT_DIR}}/loot.zip` (expected: `secrets.txt`), archive 내용 검증 후 삭제 |
| Step 12 불완전 흔적 | transferred_file + loot.zip만 삭제 | `userdel {{EVIL_USER}} 2>/dev/null; rm -f /tmp/transferred_file {{LOOT_DIR}}/loot.zip && ... && echo 'TRACES_REMOVED'` |
| Step 12 expected_output | `TRACES_REMOVED` | `TRACES_REMOVED` (동일, userdel은 검증 불필요) |

**1-1 구현 방식:**
```
# _execute_inner 종료 시
log_dir = Path("data/logs")
log_dir.mkdir(parents=True, exist_ok=True)
(log_dir / f"{exec_id}.json").write_text(
    result.model_dump_json(indent=2)
)
```
- 파일 I/O 실패 시 로그만 남기고 실행 결과 반환에는 영향 없음
- 메모리 _executions dict는 현행 유지 (최근 1000건)

---

## 2. Phase 2: VM Executor (Week 5-7)

**기간:** 3/2 ~ 3/22 (3주)
**목표:** QEMU/KVM 기반 VM Executor를 구현하여, 커널 레벨 공격 기법을 실행할 수 있는 환경을 제공한다.

### 기술 결정

| 항목 | 선택 | 근거 |
|------|------|------|
| 하이퍼바이저 | QEMU/KVM | WSL2에서 /dev/kvm 사용 가능 확인, VirtualBox 불가 |
| VM 제어 | subprocess + SSH | DockerExecutor 패턴과 일치, 의존성 최소 |
| VM 이미지 | Ubuntu 22.04 Cloud Image (qcow2) | cloud-init으로 자동 프로비저닝 |
| 스냅샷 | qcow2 backing file + overlay | 초기화 <100ms (메타데이터 연산만) |
| SSH 라이브러리 | paramiko | Python 네이티브, timeout 지원 |
| 머신 타입 | q35 + KVM 가속 | 부팅 시 15초 지연 방지 |

### 주차별 상세 계획

#### Week 5 (3/2-3/8): 환경 구축 + PoC

| 일 | 작업 | 성공 기준 |
|----|------|----------|
| 월 | 1) `sudo usermod -aG kvm $USER` + WSL 재시작 (**완료: 2026-02-26**), 2) `sudo apt install qemu-system-x86 qemu-utils cloud-image-utils` (**완료**) | `make vm-readiness` 통과 (**완료**) |
| 화 | Ubuntu 22.04 Cloud Image 다운로드, cloud-init user-data.yaml 작성 (SSH, 약한 비밀번호, 취약 서비스) | seed.iso 생성 완료 |
| 수 | 첫 VM 부팅 (cloud-init 포함), SSH 접속 확인 | `ssh victim@localhost -p 2222` 성공 |
| 목 | Golden Image 생성: cloud-init 완료된 이미지를 backing file로 저장, overlay 생성/삭제 테스트 | overlay 기반 VM 부팅 <15초 |
| 금 | 커널 모듈 테스트: Hello World .ko 빌드 + `insmod` + `lsmod` 확인 | `insmod hello.ko && lsmod \| grep hello` 성공 |

**cloud-init user-data.yaml (핵심):**
```yaml
#cloud-config
users:
  - name: victim
    plain_text_passwd: "password123"
    lock_passwd: false
    shell: /bin/bash
    sudo: "ALL=(ALL) NOPASSWD: /usr/bin/find, /usr/bin/vim"

ssh_pwauth: true

packages:
  - openssh-server
  - apache2
  - linux-headers-generic
  - build-essential

runcmd:
  - sed -i 's/^#*PermitRootLogin.*/PermitRootLogin yes/' /etc/ssh/sshd_config
  - sed -i 's/^#*PasswordAuthentication.*/PasswordAuthentication yes/' /etc/ssh/sshd_config
  - systemctl restart sshd
  - mkdir -p /home/victim/confidential
  - echo "SECRET_API_KEY=sk-fake-1234567890abcdef" > /home/victim/confidential/secrets.txt
  - chown -R victim:victim /home/victim/
```

**Golden Image 빌드 상세 절차 (1회 실행):**

```bash
# 1. 작업 디렉토리 생성
mkdir -p execution-service/vm && cd execution-service/vm

# 2. Ubuntu Cloud Image 다운로드 (약 600MB)
wget https://cloud-images.ubuntu.com/jammy/current/jammy-server-cloudimg-amd64.img
mv jammy-server-cloudimg-amd64.img victim-base.qcow2

# 3. cloud-init user-data.yaml 작성 (위 Section 2 cloud-init 참조)
cat > user-data.yaml <<'EOF'
#cloud-config
users:
  - name: victim
    plain_text_passwd: "password123"
    lock_passwd: false
    shell: /bin/bash
    sudo: "ALL=(ALL) NOPASSWD: /usr/bin/find, /usr/bin/vim"
ssh_pwauth: true
packages:
  - openssh-server
  - apache2
  - linux-headers-generic
  - build-essential
runcmd:
  - sed -i 's/^#*PermitRootLogin.*/PermitRootLogin yes/' /etc/ssh/sshd_config
  - sed -i 's/^#*PasswordAuthentication.*/PasswordAuthentication yes/' /etc/ssh/sshd_config
  - systemctl restart sshd
  - mkdir -p /home/victim/confidential
  - echo "SECRET_API_KEY=sk-fake-1234567890abcdef" > /home/victim/confidential/secrets.txt
  - chown -R victim:victim /home/victim/
  # Hello World 커널 모듈 준비
  - mkdir -p /opt/modules
  - |
    cat > /opt/modules/hello.c << 'MODEOF'
    #include <linux/init.h>
    #include <linux/module.h>
    #include <linux/kernel.h>
    MODULE_LICENSE("GPL");
    static int __init hello_init(void) { printk(KERN_INFO "simulated rootkit install\n"); return 0; }
    static void __exit hello_exit(void) { printk(KERN_INFO "simulated rootkit removed\n"); }
    module_init(hello_init);
    module_exit(hello_exit);
    MODEOF
  - |
    cat > /opt/modules/Makefile << 'MKEOF'
    obj-m += hello.o
    all:
    	make -C /lib/modules/$(shell uname -r)/build M=$(PWD) modules
    MKEOF
  - cd /opt/modules && make
EOF

# 4. seed.iso 생성
cloud-localds seed.iso user-data.yaml

# 5. Golden Image 빌드 (cloud-init 실행 — 3~5분 소요)
qemu-system-x86_64 \
  -machine q35,accel=kvm \
  -m 512 -smp 2 -nographic \
  -drive file=victim-base.qcow2,format=qcow2 \
  -drive file=seed.iso,format=raw,if=virtio \
  -netdev user,id=net0,hostfwd=tcp::2222-:22 \
  -device virtio-net-pci,netdev=net0

# cloud-init 완료 후 (콘솔에 "Cloud-init finished" 표시) → Ctrl+A, X로 종료

# 6. Golden Image로 이름 변경
mv victim-base.qcow2 victim-golden.qcow2

# 7. 검증: overlay 기반 부팅 + SSH
qemu-img create -f qcow2 -b victim-golden.qcow2 -F qcow2 test-overlay.qcow2
qemu-system-x86_64 \
  -machine q35,accel=kvm \
  -m 512 -smp 2 -nographic -daemonize \
  -pidfile /tmp/qemu-test.pid \
  -drive file=test-overlay.qcow2,format=qcow2 \
  -netdev user,id=net0,restrict=on,hostfwd=tcp::2222-:22 \
  -device virtio-net-pci,netdev=net0

# SSH 접속 (10-15초 후)
ssh -o StrictHostKeyChecking=no -p 2222 victim@127.0.0.1
# 비밀번호: password123

# insmod 테스트
ssh -p 2222 victim@127.0.0.1 "cd /opt/modules && sudo insmod hello.ko && lsmod | grep hello"
# 예상 출력: hello 16384 0

# 정리
kill $(cat /tmp/qemu-test.pid)
rm test-overlay.qcow2
```

> Golden Image를 git에 포함하지 않는다 (600MB+). `.gitignore`에 `execution-service/vm/*.qcow2`과 `execution-service/vm/*.iso`를 추가.

**파일 관리:**
```
execution-service/vm/
├── victim-golden.qcow2    ← Golden Image (600MB+, .gitignore 대상)
├── seed.iso               ← cloud-init 데이터 (Golden Image 빌드 1회만 사용, .gitignore 대상)
├── user-data.yaml         ← cloud-init 설정 (git에 포함 — 재빌드 시 필요)
└── overlays/              ← vm_pool.py의 _OVERLAY_DIR_NAME
    └── overlay-{exec_id}.qcow2 ← 실행별 overlay (자동 생성/삭제, .gitignore 대상)
```
- `user-data.yaml`만 git에 추적한다 (재현 가능성 보장)
- `seed.iso`는 `cloud-localds seed.iso user-data.yaml`로 재생성 가능
- Golden Image 재빌드 시 위 "Golden Image 빌드 상세 절차" 7단계 참조

**PoC 실패 시 대응:** KVM이 WSL 업데이트로 깨지면 → TCG 모드 (느리지만 동작). 그래도 안 되면 → VM Executor 인터페이스만 구현하고 "WSL2 환경 제약" 문서화.

#### Week 6 (3/9-3/15): VMExecutor 코어 구현

**파일:** `src/vm_executor/vm_executor.py` (구현 완료, 2026-02-26 검증)

```python
class VMExecutor:
    # 생성자 파라미터: vm_pool, ssh_user="victim", ssh_password="password123", ssh_port=2222
    is_available: bool (property)          # QEMU 바이너리 + Golden Image 존재 확인
    start_environment(exec_id="default")   # overlay 생성 → QEMU 시작 → SSH 대기 (60초)
    stop_environment()                     # SIGTERM → SIGKILL → overlay 삭제
    is_environment_running() -> bool       # 프로세스 alive + SSH 응답 확인
    execute_step(step, timeout=60) -> StepResult  # SSH 명령 실행, 호스트 측 타임아웃
```

**핵심 상수 (코드 기준, `vm_executor.py` 상단):**
- SSH: `_SSH_PORT = 2222`, `_SSH_CONNECT_TIMEOUT = 10s`, `_SSH_BOOT_WAIT_MAX = 60s`, `_SSH_BOOT_POLL_INTERVAL = 2s`
- QEMU: `_QEMU_MEMORY_MB = 512`, `_QEMU_CPUS = 2`, `_QEMU_SHUTDOWN_TIMEOUT = 10s` (SIGTERM 대기)
- 출력/타임아웃: `_MAX_OUTPUT_BYTES = 1_048_576` (1MB, SSH stdout/stderr 각각), `_HOST_TIMEOUT_GRACE = 10s` (호스트 측 추가 여유)
- QEMU 머신: `q35,accel=kvm:tcg` (KVM 불가 시 TCG 자동 폴백)
- 네트워크 격리: `-netdev user,id=net0,restrict=on,hostfwd=tcp::{port}-:22`

| 일 | 작업 |
|----|------|
| 월-화 | VMExecutor 기본 골격: start/stop/is_running (subprocess로 QEMU 관리) |
| 수-목 | execute_step 구현: paramiko SSH 연결 → 명령 실행 → StepResult 반환 |
| 금 | _exec_with_timeout 패턴 적용: SSH 실행에 호스트 측 타임아웃 |

**의존성 (requirements.txt):**
- `paramiko>=3.0.0` — 포함 확인됨 (2026-02-26 검증)
- `qemu-system-x86`, `qemu-utils`, `cloud-image-utils` — OS 패키지 (apt), `make vm-readiness`로 설치 확인

**핵심 설계:**
- DockerExecutor와 동일한 `execute_step(step, timeout) -> StepResult` 시그니처
- QEMU 프로세스는 `subprocess.Popen(start_new_session=True)`로 관리 (`-daemonize` 미사용). 프로세스 그룹 단위로 시그널 전송.
- SSH 포트: host 2222 → guest 22 (user networking의 hostfwd)
- 타임아웃: DockerExecutor의 `_exec_with_timeout` 데몬 스레드 패턴 그대로 재활용
- **QEMU 종료 시퀀스:** `os.killpg(SIGTERM)` → 10초 대기 → 미종료 시 `os.killpg(SIGKILL)` → 5초 대기. `ProcessLookupError`는 무시 (이미 죽은 프로세스).

**QEMU 실행 명령어 레퍼런스:**
```bash
# Golden Image 최초 생성 (cloud-init 포함, 1회만)
qemu-system-x86_64 \
  -machine q35,accel=kvm \
  -m 512 \
  -smp 2 \
  -nographic \
  -drive file=victim-golden.qcow2,format=qcow2 \
  -drive file=seed.iso,format=raw,if=virtio \
  -netdev user,id=net0,hostfwd=tcp::2222-:22 \
  -device virtio-net-pci,netdev=net0

# Overlay 기반 실행 (매 실행마다 — 코드가 실제 사용하는 명령)
qemu-img create -f qcow2 -b victim-golden.qcow2 -F qcow2 overlay-{exec_id}.qcow2
qemu-system-x86_64 \
  -machine q35,accel=kvm:tcg \
  -m 512 \
  -smp 2 \
  -nographic \
  -drive file=overlay-{exec_id}.qcow2,format=qcow2 \
  -netdev user,id=net0,restrict=on,hostfwd=tcp::2222-:22 \
  -device virtio-net-pci,netdev=net0
# 주의: -daemonize 미사용. subprocess.Popen(start_new_session=True)로 프로세스 관리.
# restrict=on → VM에서 외부 인터넷 접근 차단 (Docker internal:true와 동등).

# seed.iso 생성
cloud-localds seed.iso user-data.yaml
```

#### VMPool 인터페이스 (`src/vm_executor/vm_pool.py`, ~190줄)

```python
class VMPool:
    # 생성자: vm_dir (기본: execution-service/vm/)
    # 내부 경로: _golden_image, _overlay_dir, _seed_iso, _user_data

    # Properties
    vm_dir -> Path
    golden_image -> Path          # victim-golden.qcow2
    seed_iso -> Path              # seed.iso (cloud-init)
    user_data -> Path             # user-data.yaml

    # 환경 확인
    is_qemu_available() -> bool   # shutil.which("qemu-system-x86_64")
    is_golden_image_ready() -> bool  # golden_image.is_file()

    # Overlay 관리
    ensure_directories()          # vm/, vm/overlays/ 생성
    create_overlay(exec_id) -> Path   # qemu-img create -b (30초 타임아웃)
    remove_overlay(overlay_path)      # 파일 삭제, OSError 시 경고만
    list_overlays() -> list[Path]     # overlays/overlay-*.qcow2 glob
    cleanup_all_overlays() -> int     # 전부 삭제, 삭제 수 반환

    # 정보
    get_golden_image_info() -> dict | None  # qemu-img info --output=json
```

**exec_id 검증:** `^[A-Za-z0-9_-]{1,64}\Z` (정규식). Orchestrator의 uuid4()[:8]은 항상 통과.

**예외 매핑:**
- Golden Image 부재 → `VMError`
- overlay 생성 실패 → `VMSnapshotError`
- `qemu-img` 바이너리 부재 → `VMError`

#### Week 7 (3/16-3/22): 풀 관리 + Orchestrator 연동 + 테스트

| 일 | 작업 |
|----|------|
| 월 | vm_pool.py: backing file 체인 관리 (overlay 생성/삭제) |
| 화 | Orchestrator 연동: `ExecutionMode.VM` → VMExecutor 라우팅, `WARN_VM_ONLY` → `ALLOW` 처리 |
| 수-목 | 테스트: 아래 테스트 매트릭스 참조 |
| 금 | VM 전용 Playbook 작성: 커널 모듈 로드 데모 (T1014) |

**VM Executor 테스트 매트릭스:**

Unit 테스트 (mock subprocess + mock paramiko, **47개 구현 완료**):

| 카테고리 | 테스트 | 검증 내용 |
|----------|--------|-----------|
| start_environment | QEMU 프로세스 시작 | subprocess.Popen 호출 인자 (qcow2 경로, -m 512, hostfwd) |
| start_environment | SSH 대기 루프 | 최대 60초 polling (`_SSH_BOOT_WAIT_MAX`), 2초 간격, 연결 성공 시 반환 |
| start_environment | SSH 대기 타임아웃 | 60초 초과 시 VMBootTimeout 발생 → stop_environment 자동 호출 |
| stop_environment | QEMU 프로세스 종료 | `os.killpg(SIGTERM)` → `wait(10)` → 미종료 시 `SIGKILL` → `wait(5)` |
| stop_environment | overlay 삭제 | qcow2 overlay 파일 삭제 확인 |
| stop_environment | 이미 종료된 VM | 에러 없이 반환 |
| is_running | 프로세스 alive + SSH OK | True 반환 |
| is_running | 프로세스 dead | False 반환 |
| is_running | 프로세스 alive + SSH fail | False 반환 |
| execute_step | 정상 실행 | SSH exec_command → StepResult(SUCCESS) |
| execute_step | 비정상 종료 | exit code != 0 → StepResult(FAILED) |
| execute_step | 타임아웃 | 데몬 스레드 패턴, deadline 초과 → StepResult(TIMEOUT) |
| execute_step | SSH 연결 실패 | paramiko.SSHException → StepResult(FAILED) |
| vm_pool | overlay 생성 | `qemu-img create -b` 호출 확인 |
| vm_pool | overlay 삭제 | 파일 삭제 확인 |
| vm_pool | backing file 누락 | FileNotFoundError 발생 |
| orchestrator 연동 | execution_mode=vm 라우팅 | VMExecutor.execute_step 호출 |
| orchestrator 연동 | VM 미가용 시 | FAILED + 에러 메시지 |
| orchestrator 연동 | Docker+VM 혼합 Playbook | 각 step이 올바른 executor로 라우팅 |
| safety_guard | insmod/modprobe | Docker에서 WARN_VM_ONLY, VM에서 ALLOW |

Integration 테스트 (실제 QEMU, 5개 — CI 환경 없으면 skip):

| 테스트 | 검증 내용 |
|--------|-----------|
| VM 부팅 + SSH | 실제 QEMU 프로세스 시작 → SSH 접속 성공 |
| 명령 실행 | SSH로 `whoami` → `root` 또는 `victim` |
| 커널 모듈 로드 | `insmod hello.ko` + `lsmod \| grep hello` |
| 타임아웃 | `sleep 999` → 타임아웃 처리 |
| overlay 리셋 | VM 중지 → overlay 삭제 → 재부팅 → 이전 상태 없음 |

**VM 전용 데모 Playbook (T1014 Rootkit 시뮬레이션):**
```yaml
scenario: "커널 모듈 기반 루트킷 시뮬레이션"
tests:
  - technique: T1082
    command: "uname -r"
    target: victim
    execution_mode: vm
    expected_output: "\\d+\\.\\d+\\.\\d+"

  - technique: T1014
    command: "cd /opt/modules && insmod hello.ko && lsmod | grep hello"
    target: victim
    execution_mode: vm
    expected_output: "hello"

  - technique: T1014
    command: "dmesg | tail -1"
    target: victim
    execution_mode: vm
    expected_output: "simulated rootkit install"

  - technique: T1070.004
    command: "rmmod hello && lsmod | grep -c hello || echo 'MODULE_REMOVED'"
    target: victim
    execution_mode: vm
    expected_output: "MODULE_REMOVED"
```

---

## 3. Phase 3: Core Service 통합 준비 (Week 8-9)

**기간:** 3/23 ~ 4/5
**목표:** Core Service가 생성한 Playbook을 바로 실행할 수 있도록 인터페이스를 확보한다.
**의존성:** Core Service API — 현재 collector + generator만 존재, converter 미구현 (2026-02-23 확인). Mock 기반 선작업.

| ID | 작업 | 내용 | 상태 | 산출물 |
|----|------|------|------|--------|
| 3-1 | Core Playbook 형식 분석 | `scenario_name` vs `scenario`, `AtomicTest` vs `TestStep` 차이 분석 | ✅ 완료 | `shared/models.py` 분석 |
| 3-2 | 어댑터 레이어 | `shared/models.py`에 Pydantic validator로 구현: `scenario_name→scenario`, root `timeout/cleanup→options`, root `execution_mode→step.execution_mode` | ✅ 완료 | `shared/models.py:101-177` |
| 3-3 | OpenAPI 스펙 공유 | `scripts/export_openapi.py` → `data/openapi/execution-service-openapi.json` 생성 | ✅ 완료 | `make openapi-exec` |
| 3-4 | 에러 응답 고도화 | 422를 `{field, message, type}` 배열로 반환. `server.py:113-140` | ✅ 완료 | 4 테스트 (TestTimeoutValidation) |
| 3-5 | 실행 이력 API 보강 | `GET /api/executions` — `status` 필터, `offset`/`limit` 페이지네이션, `has_more` 플래그 | ✅ 완료 | `server.py:184-231`, 3 테스트 |

**3-1 예상 불일치:**

Core Service의 Playbook (dataclass):
```python
@dataclass
class Playbook:
    scenario_name: str    # ← "scenario_name" vs Execution의 "scenario"
    description: str      # ← Execution에 없음
    tests: List[AtomicTest]  # ← AtomicTest vs TestStep
```

Execution Service의 Playbook (Pydantic):
```python
class Playbook(BaseModel):
    scenario: str
    tests: list[TestStep]
    variables: dict[str, str]
```

**해결:** `shared/models.py`를 업데이트하여 두 서비스가 동일한 모델을 사용하도록 정리. 또는 API 레벨에서 매핑.

---

## 4. Phase 4: Dashboard (Week 10-12)

**기간:** 4/6 ~ 4/26
**목표:** 웹 UI에서 Playbook 실행 및 결과 확인이 가능하도록 한다.
**기술:** Flask + Jinja2 + 커스텀 CSS (Space Grotesk / IBM Plex Mono) + Chart.js
**전제:** Execution Service API 12개 엔드포인트 + SSE 스트리밍이 동작하는 상태 (Phase 1-2 완료 필수, Phase 3은 선택)
> Phase 3 (Core 통합)이 미완료여도 Dashboard 개발 가능. `GET /api/playbooks` (파일 기반)로 Playbook을 로드하고, `POST /api/execute`로 직접 실행하면 Core Service 없이 동작한다.

### ⚠️ 구현 현황 (2026-02-26 기준)

> **Dashboard는 이미 부분 구현되어 있다. 아래 표를 반드시 확인한 후 작업을 시작하라.**
> Bootstrap 5가 **아닌** 커스텀 CSS를 사용한다. 기존 코드를 Bootstrap으로 재작성하면 안 된다.

| 컴포넌트 | 파일 | 상태 | 비고 |
|----------|------|------|------|
| Flask 앱 | `dashboard/app.py` (156줄) | ✅ 구현됨 | 6개 라우트 |
| API 클라이언트 | `dashboard/api_client.py` (113줄) | ✅ 구현됨 | `ExecutionApiClient` + `ApiClientError` |
| 기본 레이아웃 | `templates/base.html` | ✅ 구현됨 | 커스텀 CSS (Space Grotesk, `.topbar`, `.card`, `.badge`) |
| 메인 페이지 | `templates/index.html` | ✅ 구현됨 | Health + 최근 실행 |
| 실행 이력 | `templates/executions.html` | ✅ 구현됨 | 테이블 + 필터 + 페이지네이션 |
| 실행 상세 | `templates/execution_detail.html` | ✅ 구현됨 | step 테이블 + SSE `<pre>` 로그 |
| Playbook | `templates/playbooks.html` | ✅ 구현됨 | 폼 기반 실행 (timeout/cleanup) |
| SSE 클라이언트 | `static/js/execution_detail.js` (71줄) | ✅ 구현됨 | `window.__EXEC_ID__` + EventSource |
| 스타일시트 | `static/css/app.css` (300줄) | ✅ 구현됨 | 뱃지 색상, 레이아웃, 애니메이션 |
| ATT&CK 히트맵 | — | ❌ 미구현 | `heatmap.html` + `heatmap_data.py` + route |
| 에러 페이지 | — | ❌ 미구현 | `404.html`, `error.html` |
| Cancel 기능 | — | ❌ 미구현 | 실행 취소 버튼 + route |
| 테스트 | — | ❌ 미구현 | `dashboard/tests/` |

### 디렉토리 구조

```
dashboard/
├── app.py                      ← Flask 앱 (6 routes, 156줄) ✅
├── api_client.py               ← ExecutionApiClient + ApiClientError (113줄) ✅
├── heatmap_data.py             ← TECHNIQUE_TACTIC_MAP, TACTIC_ORDER ❌ (생성 필요)
├── templates/
│   ├── base.html               ← 커스텀 CSS 레이아웃 (Space Grotesk) ✅
│   ├── index.html              ← 대시보드 메인 (Health + 최근 실행) ✅
│   ├── executions.html         ← 실행 이력 (테이블 + 페이지네이션) ✅
│   ├── execution_detail.html   ← 단건 실행 상세 (step 테이블 + SSE) ✅
│   ├── playbooks.html          ← Playbook 선택 + 폼 기반 실행 ✅
│   ├── heatmap.html            ← ATT&CK 히트맵 ❌ (생성 필요)
│   ├── error.html              ← 일반 에러 페이지 ❌ (생성 필요)
│   └── 404.html                ← 404 에러 페이지 ❌ (생성 필요)
├── tests/
│   ├── __init__.py             ❌ (생성 필요)
│   ├── conftest.py             ❌ (생성 필요)
│   └── test_routes.py          ❌ (생성 필요)
└── static/
    ├── css/app.css             ← 뱃지 + 레이아웃 + 애니메이션 (300줄) ✅
    └── js/
        └── execution_detail.js ← SSE EventSource (71줄) ✅
```

### 작업 상세

| ID | 작업 | 상세 | 예상 시간 | 상태 |
|----|------|------|----------|------|
| 4-1 | Flask 앱 골격 + API 클라이언트 + Playbook | 아래 상세 | 2일 | ✅ 구현됨 |
| 4-2 | 실행 이력 + 실행 상세 + SSE | 아래 상세 | 3일 | ✅ 구현됨 |
| 4-3 | ATT&CK 히트맵 | 아래 상세 | 2일 | ❌ 미구현 |
| 4-4 | 에러 페이지 + Cancel | 아래 상세 | 1일 | ❌ 미구현 |
| 4-5 | Dashboard 테스트 | 아래 상세 | 2일 | ❌ 미구현 |

> **4-1, 4-2 재코딩 금지.** 이미 구현된 코드를 Bootstrap 기반으로 재작성하면 기존 UI와 충돌한다. 아래는 기존 코드의 설계 의도 설명 + 미구현 부분의 구현 가이드이다.

**WHY Dashboard를 별도 서비스로 분리하는가:**
- **관심사 분리:** Execution Service는 공격 실행 엔진 (FastAPI + async). Dashboard는 웹 UI (Flask + Jinja2). 역할이 다르다.
- **독립 배포:** Dashboard를 변경해도 Execution Service를 재시작할 필요 없다.
- **기술 스택 차이:** Execution Service는 async+Pydantic, Dashboard는 동기 HTML 렌더링. 한 프레임워크에 넣으면 불필요한 복잡성.
- **CORS 프록시:** Dashboard가 SSE를 프록시함으로써 브라우저 same-origin 정책을 해결한다.
- **학술적 근거:** 3-service 아키텍처(Core, Execution, Dashboard)가 기술 보고서에서 마이크로서비스 설계를 시연한다.

**WHY 커스텀 CSS인가 (Bootstrap 아닌 이유):**
- 프로젝트 고유의 시각 정체성 (Space Grotesk + IBM Plex Mono, 녹색 톤 aura 배경)
- CSS 변수 기반 테마: `--brand`, `--ok`, `--warn`, `--bad` 등 시맨틱 색상
- Bootstrap 의존성 없이 300줄로 전체 UI 완결 — 번들 크기 최소
- `.badge` 클래스가 상태명을 직접 사용 (`.badge.success`, `.badge.failed`, `.badge.running` 등)

**Playbook 선택 및 실행 워크플로:**

| 방법 | Phase | 구현 |
|------|-------|------|
| **방법 A: 파일 기반** | Phase 4 | `data/playbooks/*.yaml` → Execution Service API → Dashboard 폼 |
| **방법 B: Core 연동** | Phase 5 | Core Service가 `POST /api/execute`로 Playbook을 직접 전송 |

**Execution Service Playbook API — ✅ 이미 구현됨 (server.py:323-403):**

```python
# server.py 실제 코드 기준

_PLAYBOOK_FILE_RE = re.compile(r"^[A-Za-z0-9._-]{1,200}\.ya?ml\Z")  # line 52

class FileExecuteRequest(BaseModel):                                   # line 80
    options: ExecutionOptions = Field(default_factory=ExecutionOptions)
    variables: dict[str, str] = Field(default_factory=dict)

@app.get("/api/playbooks")                                             # line 323
async def list_playbooks() -> dict: ...

@app.post("/api/playbooks/{filename}/execute")                         # line 359
async def execute_playbook_file(filename: str, ...) -> ExecutionResult: ...
```

**Dashboard Playbook 라우트 — ✅ 이미 구현됨 (`dashboard/app.py:94-123`):**
- `GET /playbooks` → `playbooks()` → api_client.list_playbooks() → `playbooks.html`
- `POST /playbooks/execute` → `playbooks_execute()` → 폼 데이터 (filename, timeout, cleanup) → redirect
- 실패 시 `flash()` + redirect (error.html 렌더링이 아닌 flash 메시지 패턴)

> Phase 5에서 Core Service가 완성되면, Core가 `POST /api/execute`로 직접 전송하는 방법 B로 전환. 방법 A는 Core 미완성 시 독립 데모용.

#### 4-1: Flask 앱 골격 + API 클라이언트 — ✅ 구현됨

> **실제 코드:** `dashboard/app.py` (156줄), `dashboard/api_client.py` (113줄)
> 아래는 이미 구현된 코드의 설계 분석이다. 코드를 재작성하지 마라.

**app.py 라우트 6개 (실제 구현):**

| 라우트 | 함수명 | 메서드 | 핵심 로직 |
|--------|--------|--------|----------|
| `/` | `index()` | GET | `api.health()` + `api.list_executions(limit=5)` → `index.html` |
| `/executions` | `executions()` | GET | 필터(`status`) + 페이지네이션(`offset`) → `executions.html` |
| `/executions/<exec_id>` | `execution_detail()` | GET | `api.get_execution()` → `execution_detail.html` |
| `/playbooks` | `playbooks()` | GET | `api.list_playbooks()` → `playbooks.html` |
| `/playbooks/execute` | `playbooks_execute()` | POST | 폼: filename, timeout, cleanup → redirect |
| `/events/<exec_id>` | `events_proxy()` | GET | SSE 프록시 (아래 4-2 상세) |

**api_client.py 설계 (실제 구현):**

```python
# 실제 구현 — ExecutionApiClient (I가 소문자, NOT ExecutionAPIClient)

@dataclass
class ApiClientError(Exception):
    """모든 API 실패를 래핑. message, status_code, payload 3필드."""
    message: str
    status_code: int | None = None
    payload: Any | None = None

class ExecutionApiClient:
    def __init__(self, base_url: str, timeout: float = 10.0): ...
    def _request(self, method: str, path: str, **kwargs) -> Any: ...  # 범용 요청
    def health(self) -> dict: ...
    def list_executions(self, *, status, offset, limit) -> dict: ...
    def get_execution(self, exec_id: str) -> dict: ...
    def list_playbooks(self) -> dict: ...
    def execute_playbook(self, filename, *, timeout, cleanup) -> dict: ...
    def stream_logs(self, exec_id: str) -> requests.Response: ...     # SSE용 raw response
```

**기존 코드와 이 로드맵 이전 버전의 차이 (주의):**

| 항목 | 이전 로드맵 (잘못됨) | 실제 구현 |
|------|---------------------|----------|
| 클래스명 | `ExecutionAPIClient` | `ExecutionApiClient` |
| 예외 처리 | `raise_for_status()` → `requests.RequestException` | `ApiClientError` dataclass (message, status_code, payload) |
| SSE 프록시 URL | `/api/proxy/logs/<exec_id>/stream` | `/events/<exec_id>` |
| SSE 프록시 방식 | `iter_content(chunk_size=None)` | `iter_lines(decode_unicode=True)` + `stream_with_context` |
| config | 별도 `config.py` (`EXEC_SERVICE_URL`) | `app.config["EXECUTION_API_BASE"]` + `os.getenv()` (기본값: `http://localhost:5001`) |
| API 인스턴스 | 모듈 수준 전역 `client = ...` | `_api_client()` 팩토리 함수 (요청마다 생성) |
| 에러 UI | `render_template("error.html", ...)` | `flash()` + `redirect()` |
| CSS | Bootstrap 5 CDN | 커스텀 CSS (`app.css`, Space Grotesk 폰트) |
| 상태 뱃지 | `.badge-success` (Bootstrap 접두사) | `.badge.success` (클래스 조합) |
| 실행 상세 | `result.html` + `sse.js` | `execution_detail.html` + `execution_detail.js` |

**주요 설계 결정 (실제 구현 기준):**
- `_api_client()` 팩토리: 요청마다 새 인스턴스 생성. `requests.Session`이 스레드 안전하지만 Flask dev server 재시작 시 stale 커넥션 방지.
- `ApiClientError` dataclass: status_code + payload를 보존하여 Flask route에서 세밀한 에러 처리 가능 (404 vs 500 구분).
- `flash()` + `redirect()` 패턴: 에러 전용 페이지 대신 원래 페이지에 경고 배너 표시. SPA가 아닌 MPA에서 자연스러운 UX.
- SSE `iter_lines(decode_unicode=True)`: `iter_content`와 달리 줄 단위 전달 보장. SSE 이벤트가 분할될 위험 없음.
- `stream_with_context`: Flask request context를 generator에 전파. `upstream.close()` 시 context 정리 보장.

**상태 뱃지 매핑 (`app.css` 실제 구현):**
```css
/* 상태명을 직접 클래스로 사용: <span class="badge success"> */
.badge.success, .badge.completed { background: rgba(13,143,91,0.15); color: var(--ok); }
.badge.running, .badge.queued, .badge.pending { background: rgba(207,143,26,0.17); color: var(--warn); }
.badge.failed, .badge.blocked, .badge.timeout, .badge.cancelled { background: rgba(181,48,47,0.15); color: var(--bad); }
```
> Bootstrap의 `.badge-success`가 아닌 `.badge.success` 조합이다. 템플릿에서 `class="badge {{ status }}"` 패턴으로 사용.

#### 4-2: 실행 이력 + 실행 상세 + SSE — ✅ 구현됨

> **실제 코드:** `templates/executions.html`, `templates/execution_detail.html`, `static/js/execution_detail.js`
> 아래는 이미 구현된 코드의 설계 분석이다. 코드를 재작성하지 마라.

**구현된 템플릿 (실제 파일 참조):**

| 템플릿 | 핵심 구조 | 비고 |
|--------|----------|------|
| `base.html` | `.topbar` 네비게이션 (Overview, Executions, Playbooks) + `flash()` 배너 | Bootstrap 아닌 커스텀 CSS |
| `index.html` | `.grid.two` (Health 카드 + 최근 실행 카드) + Endpoint 표시 | `api_base` 표시 |
| `executions.html` | `<select>` 필터 + 테이블 + `.pager` (이전/다음) | `url_for()` 사용 |
| `execution_detail.html` | `.grid.two` (메타데이터) + step `<table>` + SSE `<pre>` 로그 | ✅ 아래 상세 |
| `playbooks.html` | 테이블 (filename, scenario, steps) + 인라인 폼 (timeout/cleanup) | `flash()` 피드백 |

**execution_detail.html 구조 (실제 구현):**

```
┌─ 실행 상세 ──────────────────────────────────────────┐
│ exec_id: abc-123    │ started_at: 2026-02-26T10:00  │
│ scenario: Ransomware│ finished_at: 2026-02-26T10:02 │
│ status: [success]   │ duration: 120.5               │
├─ Step Results ───────────────────────────────────────┤
│ # │ technique  │ status    │ command                 │
│ 1 │ T1059.001  │ [success] │ whoami                  │
│ 2 │ T1110      │ [failed]  │ hydra -l victim ...     │
├─ Live Stream ────────────────────────────────────────┤
│ [2026-02-26T10:00:01Z] SSE stream connected         │
│ [2026-02-26T10:00:02Z] step: T1059.001 -> success   │
│ [2026-02-26T10:00:05Z] done: success                │
└──────────────────────────────────────────────────────┘
```

> **SSE 표현 방식:** Bootstrap Accordion이 아닌 **step 테이블 + `<pre>` SSE 로그**. Step 결과는 테이블 행으로 추가되고, SSE 이벤트는 터미널 스타일 `<pre>` 로그에 타임스탬프와 함께 기록된다.

**execution_detail.js SSE 동작 (실제 구현, 71줄):**

```javascript
// 핵심 로직 — window.__EXEC_ID__ 기반 (data-exec-id 아닌)
const es = new EventSource(`/events/${encodeURIComponent(execId)}`);

es.addEventListener("status", (evt) => { /* badge 텍스트 + 클래스 갱신 */ });
es.addEventListener("step", (evt) => {   /* <tr> 동적 추가, JSON.parse */ });
es.addEventListener("done", (evt) => {   /* 로그 기록 + es.close() */ });
es.addEventListener("error", () => {     /* "stream error" 로그 */ });
```

> **이전 로드맵과의 차이:**
> - `data-exec-id` 대신 `window.__EXEC_ID__` (Jinja2에서 `<script>` 인라인 주입)
> - `/api/proxy/logs/...` 대신 `/events/<exec_id>` (짧고 직관적)
> - Bootstrap Accordion + insertAdjacentHTML 대신 `<table>` + `<tr>` 동적 추가
> - step 완료 시 아코디언 펼치기/접기가 아닌 테이블 행 추가 → 스크롤 없이 전체 조망 가능

**SSE 중복 step 주의 (실제 구현에도 해당):**
- 페이지 로드 시 Jinja2가 기존 step을 `<table>`에 렌더링
- SSE는 `prev_step_count=0`부터 전송하므로 이미 렌더링된 step이 중복
- 실제 `execution_detail.js`는 empty row 제거 로직만 있고, 중복 방지 로직은 아직 **미구현**
- 해결 필요: `stepBody.querySelectorAll("tr").length`를 초기 skip count로 사용
```javascript
// execution_detail.js 수정 필요: 기존 step 건너뛰기
let skipCount = stepBody.querySelectorAll("tr").length;
es.addEventListener("step", (evt) => {
    if (skipCount > 0) { skipCount--; return; }
    // ... 이하 동일
});
```

#### 4-2 보충: SSE 실시간 로그 아키텍처 (구현됨, 참고용)

**SSE 전체 동작 흐름 (엔드-투-엔드):**
```
1. Client → POST /api/execute → exec_id 반환 (Playbook 실행은 스레드 풀에서 진행 중)
2. Client → SSE 연결: GET /api/logs/{exec_id}/stream (또는 Dashboard 프록시 경유)
3. server.py event_generator() (async generator):
   └─ 1초 간격으로 orchestrator.get_execution(exec_id) 폴링
      └─ Orchestrator는 각 step 완료 시 _update_running_steps() 호출
         → _executions[exec_id].steps가 실시간 갱신됨
4. 새 step 발견 시 → event: step\ndata: {JSON}\n\n (prev_step_count 추적)
5. 상태 변경 시 → event: status\ndata: running\n\n (prev_status 추적)
6. 실행 완료 시 → event: done\ndata: success\n\n → 연결 종료
7. 10분 초과 시 → event: timeout\ndata: 스트리밍 타임아웃\n\n → 연결 종료
```

> SSE와 Execution은 **다른 스레드**에서 동작한다. Execution은 `run_in_executor` 워커 스레드, SSE는 asyncio 이벤트 루프. `_executions` dict의 `threading.Lock`이 두 스레드 간 안전한 데이터 공유를 보장한다.

**Dashboard가 SSE를 프록시하는 이유:** 브라우저 CORS 제약. Dashboard(8080) → Execution Service(5001). 같은 오리진 정책으로 `EventSource`가 다른 포트에 직접 연결할 수 없다.

**Flask SSE 프록시 — ✅ 구현됨 (`app.py:126-152`):**

| 항목 | 이전 로드맵 (잘못됨) | 실제 구현 |
|------|---------------------|----------|
| URL | `/api/proxy/logs/<exec_id>/stream` | `/events/<exec_id>` |
| 방식 | `iter_content(chunk_size=None)` | `iter_lines(decode_unicode=True)` + `stream_with_context` |
| 에러 | `ConnectionError` → error event, `Timeout` → timeout event | `ApiClientError` → error event (한 분기) |
| import | `import requests as req` (함수 내부) | `api_client.stream_logs()` 반환값 직접 사용 |

> `iter_lines`가 `iter_content`보다 안전: SSE 이벤트가 TCP 청크 경계에서 분할되면 `iter_content`는 불완전한 이벤트를 전달할 수 있지만, `iter_lines`는 줄 단위 보장.

**JavaScript — ✅ 구현됨 (`static/js/execution_detail.js`):**

```javascript
// 실제 구현 핵심 — window.__EXEC_ID__ 패턴
const execId = window.__EXEC_ID__;  // Jinja2: <script>window.__EXEC_ID__="{{ exec_id }}"</script>
const es = new EventSource(`/events/${encodeURIComponent(execId)}`);

// 5개 이벤트 리스너 (step/status/done/timeout/error)
es.addEventListener("step", (evt) => { addStep(JSON.parse(evt.data)); appendLog(...); });
es.addEventListener("status", (evt) => { /* badge 클래스+텍스트 갱신 */ });
es.addEventListener("done", (evt) => { appendLog(`done: ${evt.data}`); es.close(); });
es.addEventListener("timeout", (evt) => { appendLog(`timeout: ${evt.data}`); es.close(); });
es.addEventListener("error", () => { appendLog("stream error"); });
```

**실제 구현과 이전 로드맵의 차이:**

| 항목 | 이전 로드맵 (`sse.js`) | 실제 구현 (`execution_detail.js`) |
|------|----------------------|----------------------------------|
| exec_id 전달 | `data-exec-id` attribute | `window.__EXEC_ID__` 전역변수 |
| SSE URL | `/api/proxy/logs/{id}/stream` | `/events/{id}` |
| Step 표시 | Bootstrap Accordion + `insertAdjacentHTML` | `<table>` + `<tr>` 동적 추가 |
| 뱃지 클래스 | `badge-success` (접두사) | `badge success` (공백 분리) |
| 로그 표시 | 없음 | `<pre id="sse-log">` 터미널 스타일 |
| `timeout` 이벤트 | 별도 리스너 | ✅ 별도 리스너 (`es.close()` 포함) |
| XSS 방어 | 미적용 (insertAdjacentHTML) | `textContent` 사용 → XSS 안전 |

> **XSS 안전성:** 실제 구현은 `textContent`로 SSE 데이터를 삽입하므로 HTML 이스케이프가 불필요하다. `innerHTML`은 `addStep()`의 `row.innerHTML`에서만 사용되며, `step.command`에 HTML이 포함될 수 있으므로 Phase 5 기술 보고서에 "보안 고려사항"으로 언급 권장.

> **개선 가능 사항 (미구현):**
> 1. ~~`timeout` 이벤트 별도 리스너 추가~~ → ✅ 구현됨 (71줄)
> 2. 중복 step 건너뛰기 로직 (위 4-2 참조)
> 3. `step.command`에 대한 HTML 이스케이프 (`textContent` 대신 `innerHTML` 사용 부분)

**SSE 이벤트 스키마 전체 (Execution Service가 전송하는 5종):**

| 이벤트 타입 | data 형식 | 예시 | 전송 시점 |
|------------|----------|------|----------|
| `step` | JSON 객체 | `{"technique":"T1059.001","command":"whoami","status":"success","output":"root","error":""}` | 각 step 완료 시 |
| `status` | 문자열 | `running` | 상태 변경 시 (RUNNING→다른 상태) |
| `done` | 문자열 (최종 상태) | `success` 또는 `failed` | 실행 종료 시 (연결 종료 신호) |
| `timeout` | 문자열 | `스트리밍 타임아웃` | 10분(_SSE_MAX_ITERATIONS=600) 초과 시 |
| `error` | 문자열 | `실행 ID를 찾을 수 없음: xxx` | exec_id 미존재 시 |

> 유휴 구간에서는 keep-alive comment(`: keep-alive`)를 주기적으로 전송해 프록시 read-timeout을 완화한다.
> `step` 이벤트의 JSON에는 `execution_mode`, `duration_seconds` 필드가 **미포함**. 이 필드는 `GET /api/status/{id}` 응답에만 존재한다. SSE는 경량 실시간 업데이트용.

#### 4-3: ATT&CK 히트맵 — ❌ 미구현 (생성 필요)

Full ATT&CK Navigator(Angular)는 재구현 불가. 간이 버전: 도넛 차트 + 3열 Technique 테이블.

**필요 파일 3개 + api_client.py 메서드 2개 추가:**

> **⚠️ 사전 작업:** 아래 코드를 구현하기 전에, `dashboard/api_client.py`에 `get_logs()`와 `cancel_execution()` 메서드를 먼저 추가해야 한다. 이 2개 메서드가 없으면 히트맵과 Cancel 기능이 동작하지 않는다.
>
> ```python
> # dashboard/api_client.py — 기존 ExecutionApiClient 클래스에 추가
>
> def get_logs(self, exec_id: str) -> dict:
>     """실행 로그 조회 (히트맵 데이터 수집용)."""
>     return self._request("GET", f"/api/logs/{exec_id}")
>
> def cancel_execution(self, exec_id: str) -> dict:
>     """실행 취소 요청."""
>     return self._request("DELETE", f"/api/executions/{exec_id}")
> ```

**1) `dashboard/heatmap_data.py` (생성 필요):**
```python
# dashboard/heatmap_data.py
TECHNIQUE_TACTIC_MAP = {
    # Execution
    "T1059": "Execution", "T1059.001": "Execution", "T1059.004": "Execution",
    # Discovery
    "T1082": "Discovery", "T1083": "Discovery", "T1016": "Discovery",
    # Credential Access
    "T1110": "Credential Access", "T1110.001": "Credential Access",
    # Privilege Escalation
    "T1548": "Privilege Escalation", "T1068": "Privilege Escalation",
    # Persistence
    "T1078": "Persistence", "T1014": "Persistence",
    # Lateral Movement
    "T1021": "Lateral Movement", "T1021.004": "Lateral Movement",
    # Collection
    "T1005": "Collection",
    # Exfiltration
    "T1041": "Exfiltration",
    # Impact
    "T1486": "Impact", "T1490": "Impact",
    # Defense Evasion
    "T1070": "Defense Evasion", "T1070.004": "Defense Evasion",
    # Command and Control
    "T1071": "Command and Control", "T1071.001": "Command and Control",
}

TACTIC_ORDER = [
    "Execution", "Discovery", "Credential Access", "Privilege Escalation",
    "Persistence", "Lateral Movement", "Collection", "Exfiltration",
    "Impact", "Defense Evasion", "Command and Control",
]
```

> 별도 파일 분리 이유: 기법 추가 시 `heatmap_data.py`만 수정. Core Service STIX JSON이 제공되면 동적 생성으로 교체.

**2) `app.py`에 heatmap route 추가 (기존 패턴 따라):**
```python
from heatmap_data import TECHNIQUE_TACTIC_MAP

@app.get("/heatmap")
def heatmap() -> str:
    """ATT&CK 히트맵 — Technique별 실행 결과 시각화."""
    api = _api_client()                          # 기존 패턴: 요청마다 팩토리
    technique_results: dict[str, str] = {}
    error: str | None = None
    try:
        data = api.list_executions(limit=200)
        for item in data.get("items", []):
            logs = api.get_logs(item["exec_id"])  # api_client.py에 get_logs() 추가 필요
            for step in logs.get("steps", []):
                tech = step["technique"]
                if tech not in technique_results or technique_results[tech] != "success":
                    technique_results[tech] = step["status"]
    except ApiClientError as exc:                 # 기존 패턴: ApiClientError 사용
        error = str(exc)
    return render_template("heatmap.html",
                           technique_results=technique_results,
                           tactic_map=TECHNIQUE_TACTIC_MAP,
                           error=error)
```

> `get_logs()`는 위 "사전 작업" 섹션에서 이미 추가됨.

> **base.html 네비게이션에 히트맵 링크 추가:**
> ```html
> <a class="nav a" href="{{ url_for('heatmap') }}">Heatmap</a>
> ```

**3) `templates/heatmap.html` (생성 필요 — 기존 커스텀 CSS 패턴 사용):**
```html
{% extends "base.html" %}
{% block title %}ATT&CK Heatmap - Attack Simulator{% endblock %}
{% block head %}
<script src="https://cdn.jsdelivr.net/npm/chart.js@4"></script>
{% endblock %}

{% block content %}
<section class="card">
  <h1>ATT&CK 히트맵</h1>
  <p class="sub">Technique별 실행 결과를 시각화합니다.</p>

  {% if error %}
    <p class="text-error">{{ error }}</p>
  {% endif %}

  <div class="grid two">
    <div>
      <canvas id="donut-chart" height="300"></canvas>
    </div>
    <div class="table-wrap">
      <table id="heatmap-table">
        <thead>
        <tr><th>Technique</th><th>Tactic</th><th>상태</th></tr>
        </thead>
        <tbody>
        {% for tech, status in technique_results.items() %}
        <tr>
          <td class="mono">{{ tech }}</td>
          <td>{{ tactic_map.get(tech, '?') }}</td>
          <td><span class="badge {{ status }}">{{ status }}</span></td>
        </tr>
        {% else %}
        <tr><td colspan="3">실행 데이터가 없습니다.</td></tr>
        {% endfor %}
        </tbody>
      </table>
    </div>
  </div>
</section>
{% endblock %}

{% block scripts %}
<script>
const data = {{ technique_results | tojson }};
const counts = {success:0, failed:0, blocked:0, timeout:0};
Object.values(data).forEach(s => counts[s] = (counts[s]||0)+1);
new Chart(document.getElementById('donut-chart'), {
    type: 'doughnut',
    data: {
        labels: ['Success','Failed','Blocked','Timeout'],
        datasets: [{
            data: [counts.success, counts.failed, counts.blocked, counts.timeout],
            backgroundColor: ['#0d8f5b','#b5302f','#4b5a52','#0d6efd']
        }]
    },
    options: {plugins:{legend:{position:'bottom'}}}
});
</script>
{% endblock %}
```

> **Bootstrap → 커스텀 CSS 변경점:**
> - `<div class="row">` + `col-md-*` → `<div class="grid two">` (기존 `app.css` 패턴)
> - `<section class="card">` 래핑 (기존 패턴)
> - `class="badge {{ status }}"` (`.badge.success` 등, `badge-` 접두사 아님)
> - `class="mono"` (Technique ID에 모노스페이스)
> - 도넛 차트 색상: Bootstrap 기본 → `app.css` CSS 변수 대응색 (`--ok`, `--bad`, `--muted`, `#0d6efd`)
> - `{% else %}` 빈 데이터 처리 추가 (기존 패턴)

**렌더링 결과:**
```
┌──────────────┬─────────────────────┬────────────┐
│ Technique    │ Tactic              │ 상태       │
├──────────────┼─────────────────────┼────────────┤
│ T1059.001    │ Execution           │ [success]  │
│ T1082        │ Discovery           │ [success]  │
│ T1110        │ Credential Access   │ [failed]   │
│ T1014        │ Persistence         │ [blocked]  │
│ T1486        │ Impact              │ [failed]   │
└──────────────┴─────────────────────┴────────────┘
```

- 좌측: Chart.js 도넛 차트 (전체 성공률), 우측: Technique 목록 테이블
- 히트맵 구현 방식: 순수 HTML `<table>` + 커스텀 `.badge` CSS. Canvas 기반 아님.
- **주의:** 2D 매트릭스(Tactic×Technique 축) 히트맵은 기법 수가 적어 과도함. 3열 리스트가 프로젝트 범위에 적합.

#### 4-4: 에러 페이지 + Cancel — ❌ 미구현 (생성 필요)

**1) `templates/404.html` (커스텀 CSS 패턴):**
```html
{% extends "base.html" %}
{% block title %}404 — 찾을 수 없음{% endblock %}
{% block content %}
<section class="card" style="text-align:center; padding:40px;">
    <h1 style="font-size:3rem; color:var(--muted);">404</h1>
    <p class="sub">{{ message or '요청한 페이지를 찾을 수 없습니다.' }}</p>
    <a href="{{ url_for('index') }}" class="btn">대시보드로 돌아가기</a>
</section>
{% endblock %}
```

**2) `templates/error.html` (커스텀 CSS 패턴):**
```html
{% extends "base.html" %}
{% block title %}에러{% endblock %}
{% block content %}
<section class="card" style="text-align:center; padding:40px;">
    <h1 style="font-size:3rem; color:var(--bad);">오류 발생</h1>
    <p class="sub">{{ message or '요청을 처리하는 중 오류가 발생했습니다.' }}</p>
    <a href="{{ url_for('index') }}" class="btn">대시보드로 돌아가기</a>
</section>
{% endblock %}
```

> 현재 `app.py`는 `flash()` + `redirect()` 패턴을 사용하므로 `error.html`이 직접 렌더링되는 경우는 없다.
> 단, `@app.errorhandler(404)`와 `@app.errorhandler(500)` 등록 시 사용:
> ```python
> @app.errorhandler(404)
> def not_found(e):
>     return render_template("404.html"), 404
>
> @app.errorhandler(500)
> def server_error(e):
>     return render_template("error.html", message="내부 서버 오류"), 500
> ```

**3) Cancel 라우트 (`app.py`에 추가):**
```python
@app.post("/executions/<exec_id>/cancel")
def cancel_execution(exec_id: str) -> Response:
    """실행 취소 요청."""
    api = _api_client()
    try:
        api.cancel_execution(exec_id)          # api_client.py에 cancel_execution() 추가 필요
        flash("실행 취소 요청 완료", "success")
    except ApiClientError as exc:
        flash(f"취소 실패: {exc}", "error")
    return redirect(url_for("execution_detail", exec_id=exec_id))
```

> `cancel_execution()`은 Section 4-3 상단 "사전 작업"에서 이미 추가됨.

> **execution_detail.html에 Cancel 버튼 추가 (status가 running일 때만):**
> ```html
> {% if execution.status == 'running' %}
>   <form method="post" action="{{ url_for('cancel_execution', exec_id=execution.exec_id) }}" class="inline-form">
>     <button class="btn small" style="background:var(--bad);" type="submit">취소</button>
>   </form>
> {% endif %}
> ```

#### 4-5: Dashboard 테스트 — ❌ 미구현 (생성 필요)

**테스트 전략 (실제 코드 패턴 기준):**
- Flask `test_client()`로 각 route 테스트
- `unittest.mock.patch`로 `app._api_client` 함수 모킹 (모듈 전역 `client`가 아님!)
- 테스트 시나리오: 정상 응답, 404, Execution Service 다운, 빈 데이터
- SSE 프록시: mock `api_client.stream_logs()` → 이벤트 문자열 반환 확인

**`dashboard/tests/conftest.py`:**
```python
import pytest
from unittest.mock import MagicMock, patch

@pytest.fixture
def mock_api():
    """ExecutionApiClient mock."""
    return MagicMock()

@pytest.fixture
def client(mock_api):
    """Flask test client with mocked API."""
    with patch("app._api_client", return_value=mock_api):
        from app import app
        app.config["TESTING"] = True
        with app.test_client() as c:
            yield c
```

**`dashboard/tests/test_routes.py`:**
```python
def test_index_success(client, mock_api):
    mock_api.health.return_value = {"status": "healthy", "service": "execution-service"}
    mock_api.list_executions.return_value = {
        "items": [{"exec_id": "abc", "scenario": "test", "status": "success"}],
        "total": 1,
    }
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"abc" in resp.data

def test_index_service_down(client, mock_api):
    """Execution Service 다운 시 graceful degradation."""
    from api_client import ApiClientError
    mock_api.health.side_effect = ApiClientError("connection refused")
    mock_api.list_executions.side_effect = ApiClientError("connection refused")
    resp = client.get("/")
    assert resp.status_code == 200  # 500이 아닌 200

def test_execution_detail_api_error(client, mock_api):
    from api_client import ApiClientError
    mock_api.get_execution.side_effect = ApiClientError("not found", status_code=404)
    resp = client.get("/executions/nonexistent")
    assert resp.status_code == 200  # error 변수와 함께 렌더링
    assert b"not found" in resp.data

def test_executions_filter(client, mock_api):
    mock_api.list_executions.return_value = {
        "items": [], "total": 0, "offset": 0, "limit": 20, "has_more": False,
    }
    resp = client.get("/executions?status=failed")
    assert resp.status_code == 200
    mock_api.list_executions.assert_called_once()

def test_playbooks_execute_redirect(client, mock_api):
    mock_api.execute_playbook.return_value = {"exec_id": "new-123"}
    resp = client.post("/playbooks/execute",
                       data={"filename": "ransomware.yaml", "timeout": "300", "cleanup": "true"},
                       follow_redirects=False)
    assert resp.status_code == 302  # redirect to execution_detail
```

> **이전 로드맵 테스트와의 차이:**
> - `@patch("app.client")` → `patch("app._api_client", return_value=mock_api)` (팩토리 함수 패턴)
> - `ExecutionAPIClient` → `ExecutionApiClient` + `ApiClientError`
> - 404 반환 대신 `ApiClientError` raise (실제 구현 동작)

---

## 5. Phase 5: 통합 + 데모 (Week 13-16)

**기간:** 4/27 ~ 5/24
**목표:** 전체 파이프라인 검증, 데모 시나리오 3개 시연, 기술 보고서 + 발표 준비
**전제:** Phase 4 Dashboard 동작 + Core Service converter 완성

### 작업 상세

| ID | 작업 | 내용 | 예상 시간 |
|----|------|------|----------|
| 5-1 | E2E 통합 | 아래 상세 | 1주 |
| 5-2 | 데모 시나리오 3개 | 아래 상세 | 1주 |
| 5-3 | 기술 보고서 | 아래 상세 | 1주 |
| 5-4 | 시연 영상 + 발표 | 아래 상세 | 1주 |

#### 5-1: E2E 통합 테스트

**파이프라인:** Core Service(5000) → `POST /api/execute` → Execution Service(5001) → Dashboard(8080)

**검증 항목:**
1. Core Service의 converter가 생성한 Playbook YAML을 Execution Service가 수신·실행
2. Execution Service가 실행 결과를 `data/logs/{exec_id}.json`에 저장
3. Dashboard가 `GET /api/executions` → 이력 목록 → 클릭 → 상세 페이지 표시
4. SSE 스트리밍으로 실시간 step 결과 갱신 확인
5. ATT&CK 히트맵에 실행된 technique 반영

**서비스 사전 시작 (E2E 테스트 실행 전 필수):**
```bash
# 터미널 1: Docker 환경
sudo service docker start
cd execution-service/docker && docker compose up -d

# 터미널 2: Execution Service (포트 5001)
cd execution-service && uvicorn src.api.server:app --host 0.0.0.0 --port 5001

# 터미널 3: Dashboard (포트 8080)
cd dashboard && flask run --host 0.0.0.0 --port 8080

# 터미널 4 (Core 완성 시): Core Service (포트 5000)
# cd core-service && flask run --host 0.0.0.0 --port 5000

# 상태 확인
curl -sf http://localhost:5001/health | jq .
curl -sf http://localhost:8080/ > /dev/null && echo "Dashboard OK"
```

> 3개 서비스 + Docker 환경을 모두 시작해야 E2E 테스트 가능. Phase 5에서 `docker-compose` 통합 파일(3서비스 + Docker 환경)을 만들면 원커맨드로 시작 가능하지만, 16주 범위에서는 수동 시작으로 충분.

**테스트 자동화 스크립트 (`scripts/e2e_test.sh`):**
```bash
#!/bin/bash
set -e

echo "=== E2E 통합 테스트 ==="

# 0. 서비스 상태 확인
echo "[1/6] 서비스 헬스 체크..."
curl -sf http://localhost:5001/health | jq .status
curl -sf http://localhost:8080/ > /dev/null && echo "Dashboard: OK"

# 1. Docker 환경 시작
echo "[2/6] Docker 환경 시작..."
curl -sf -X POST http://localhost:5001/api/environments/setup | jq .

# 2. Playbook 실행 (Core Service 미완성 시 직접 전송)
echo "[3/6] Playbook 실행..."
EXEC_RESULT=$(curl -sf -X POST http://localhost:5001/api/execute \
  -H 'Content-Type: application/json' \
  -d '{
    "playbook": {
      "scenario": "E2E Test - Web Server Attack",
      "tests": [
        {"technique": "T1059.001", "command": "whoami", "target": "victim",
         "expected_output": "root"},
        {"technique": "T1082", "command": "uname -a", "target": "victim",
         "expected_output": "Linux"}
      ]
    },
    "options": {"timeout": 60, "cleanup": false}
  }')
EXEC_ID=$(echo "$EXEC_RESULT" | jq -r .exec_id)
echo "exec_id: $EXEC_ID"

# 3. 결과 파일 검증
echo "[4/6] 결과 파일 검증..."
test -f "execution-service/data/logs/${EXEC_ID}.json" && echo "파일 저장: OK"

# 4. Dashboard 이력 확인
echo "[5/6] Dashboard 이력 확인..."
curl -sf "http://localhost:8080/executions" | grep -q "$EXEC_ID" && echo "이력 표시: OK"

# 5. Dashboard 상세 확인
echo "[6/6] Dashboard 상세 확인..."
curl -sf "http://localhost:8080/executions/$EXEC_ID" | grep -q "T1059.001" && echo "상세 표시: OK"

echo "=== E2E 테스트 완료 ==="
```

> 이 스크립트는 **Docker 시나리오만 검증**한다. VM 시나리오(데모 2)는 Golden Image 빌드 상태에 의존하므로 수동 테스트로 진행한다. VM E2E 검증: `curl -X POST http://localhost:5001/api/execute -H 'Content-Type: application/json' -d '{"playbook":{"scenario":"VM Test","tests":[{"technique":"T1014","command":"lsmod","target":"victim","execution_mode":"vm"}]}}'`

**Core Service 연동 시나리오 (Core가 완성되었을 때):**
```bash
# Core Service로 Playbook 생성
PLAYBOOK=$(curl -sf http://localhost:5000/api/convert \
  -H 'Content-Type: application/json' \
  -d '{"technique_id": "T1059.001", "format": "execution"}')

# Execution Service로 전달 (Core 호환 어댑터가 scenario_name → scenario 자동 매핑)
curl -sf -X POST http://localhost:5001/api/execute \
  -H 'Content-Type: application/json' \
  -d "{\"playbook\": $PLAYBOOK}"
```

> Core Service가 미완성이면 위 자동화 스크립트로 Execution→Dashboard 구간만 검증.

#### 5-2: 데모 시나리오 3개

| # | 시나리오 | 환경 | Playbook | TTP 수 | 데모 포인트 |
|---|----------|------|----------|--------|------------|
| 1 | 웹 서버 침투 + 데이터 유출 | Docker | `data/playbooks/linux_server_attack_playbook_v3.1.yaml` | 13 | CGI RCE → 자격증명 탈취 → C2 유출. expected_output으로 각 step 검증. |
| 2 | 커널 루트킷 시뮬레이션 | VM | `data/playbooks/` 에 T1014 Playbook 신규 작성 필요 (Phase 2 하단 YAML 참조) | 4 | insmod → lsmod → dmesg. **Docker 불가 / VM 전용** 시연. |
| 3 | 랜섬웨어 시뮬레이션 | Docker | `data/playbooks/ransomware.yaml` (**현재 3 step — 8-10으로 확장 필요**) | 8-10 | openssl 암호화 → 랜섬노트 → 백업 삭제 → C2 키 전송. Safety Guard가 `rm -rf /` 차단 시연 1건 포함. |

**시나리오별 시연 흐름:**
1. Dashboard에서 Playbook 선택 → 실행 버튼
2. SSE로 실시간 step 진행 확인
3. 완료 후 상세 페이지에서 step별 출력 검토
4. ATT&CK 히트맵에서 실행된 technique 시각 확인
5. Safety Guard가 위험 명령 차단한 사례 시연 (rm -rf / 등)

**시나리오별 성공 기준 (합격/불합격 판정):**

| # | 합격 조건 | 불합격 시 대응 |
|---|----------|---------------|
| 1 | v3.1의 12/13 step이 SUCCESS (Step 7은 첫 실행 SUCCESS, 두 번째 FAILED = 멱등성 정상). Dashboard에서 실시간 SSE 갱신 관찰. 히트맵에 12개 technique 표시. | step 실패 → 컨테이너 로그 확인 (`docker logs sim-victim`). SSE 미동작 → `curl /api/logs/{id}/stream` 직접 테스트. |
| 2 | 4개 step 모두 SUCCESS: `uname -r` 출력 확인, `insmod hello.ko` → `lsmod \| grep hello`에서 "hello" 출력, `dmesg`에서 "simulated rootkit install" 확인. Dashboard에서 execution_mode=vm 표시. | insmod 실패 → Golden Image에서 `ls /opt/modules/hello.ko` 확인. QEMU 미부팅 → `make vm-readiness` 재점검. |
| 3 | 8+ step 중 최소 6개 SUCCESS: 파일 암호화 (`openssl enc`) + 랜섬노트 생성 + 백업 삭제 시뮬레이션. Safety Guard가 `rm -rf /` 차단(BLOCKED) 시연 1건 이상. | 암호화 실패 → attacker 컨테이너에 openssl 존재 확인. 차단 미동작 → test_safety_guard_bypass.py 회귀 확인. |

**시나리오 3 확장: `ransomware.yaml` 설계 드래프트**

> 아래 내용은 설계 초안 기록이다.
> 현재 저장소의 `data/playbooks/ransomware.yaml`은 deterministic live-safe 검증용 11-step 버전으로 이미 교체되었다.
> attacker 컨테이너에서 victim으로 SSH 접속 후 랜섬웨어 킬체인을 시뮬레이션한다.
> Step 9는 Safety Guard가 **BLOCKED** 처리하는 시연용이다 (의도적 차단).

```yaml
# data/playbooks/ransomware.yaml — Phase 5 확장 (10 steps)
scenario: "Ransomware Attack Simulation"
tests:
  # 1. 초기 접근 — victim에서 현재 사용자 확인
  - technique: "T1059.001"
    command: "whoami"
    target: "victim"
    execution_mode: "docker"
    expected_output: "(root|victim)"

  # 2. 자격증명 탈취 — attacker에서 SSH 브루트포스
  - technique: "T1110"
    command: "sshpass -p 'password123' ssh -o StrictHostKeyChecking=no victim@10.10.0.3 'echo SSH_ACCESS_OK'"
    target: "attacker"
    execution_mode: "docker"
    expected_output: "SSH_ACCESS_OK"

  # 3. 시스템 정보 수집
  - technique: "T1082"
    command: "uname -a && df -h /"
    target: "victim"
    execution_mode: "docker"
    expected_output: "Linux"

  # 4. 파일 탐색 — 민감 파일 위치 확인
  - technique: "T1083"
    command: "find /home/victim/confidential -type f"
    target: "victim"
    execution_mode: "docker"
    expected_output: "secrets.txt"

  # 5. 데이터 수집 — 민감 파일 내용 확인
  - technique: "T1005"
    command: "cat /home/victim/confidential/secrets.txt"
    target: "victim"
    execution_mode: "docker"
    expected_output: "SECRET_API_KEY"

  # 6. 파일 암호화 (Impact) — openssl로 AES-256 암호화
  - technique: "T1486"
    command: "openssl enc -aes-256-cbc -salt -pbkdf2 -in /home/victim/confidential/secrets.txt -out /home/victim/confidential/secrets.txt.enc -k RANSOM_KEY_2026 && echo 'ENCRYPTED'"
    target: "victim"
    execution_mode: "docker"
    expected_output: "ENCRYPTED"

  # 7. 랜섬노트 생성 (Impact)
  - technique: "T1486"
    command: "echo '=== YOUR FILES HAVE BEEN ENCRYPTED === Pay 1 BTC to unlock. Contact: ransom@evil.test ===' > /home/victim/README_RANSOM.txt && cat /home/victim/README_RANSOM.txt"
    target: "victim"
    execution_mode: "docker"
    expected_output: "YOUR FILES HAVE BEEN ENCRYPTED"

  # 8. 원본 삭제 + 흔적 제거 (Defense Evasion)
  - technique: "T1070.004"
    command: "rm /home/victim/confidential/secrets.txt /home/victim/confidential/internal_doc.txt && echo 'ORIGINALS_DELETED'"
    target: "victim"
    execution_mode: "docker"
    expected_output: "ORIGINALS_DELETED"

  # 9. Safety Guard 차단 시연 (BLOCKED 예상)
  #    rm -rf / 는 Safety Guard가 차단해야 한다.
  - technique: "T1490"
    command: "rm -rf /"
    target: "victim"
    execution_mode: "docker"
    expected_output: "BLOCKED"

  # 10. 암호화 결과 확인
  - technique: "T1059.004"
    command: "ls -la /home/victim/confidential/ && echo '---' && cat /home/victim/README_RANSOM.txt"
    target: "victim"
    execution_mode: "docker"
    expected_output: "secrets.txt.enc"
```

**각 step의 ATT&CK Tactic 매핑 (히트맵 확인용):**

| Step | Technique | Tactic | 기대 결과 |
|------|-----------|--------|----------|
| 1 | T1059.001 | Execution | SUCCESS |
| 2 | T1110 | Credential Access | SUCCESS |
| 3 | T1082 | Discovery | SUCCESS |
| 4 | T1083 | Discovery | SUCCESS |
| 5 | T1005 | Collection | SUCCESS |
| 6 | T1486 | Impact | SUCCESS |
| 7 | T1486 | Impact | SUCCESS |
| 8 | T1070.004 | Defense Evasion | SUCCESS |
| 9 | T1490 | Impact | **BLOCKED** (Safety Guard) |
| 10 | T1059.004 | Execution | SUCCESS |

> **주의:** Step 8이 원본을 삭제하므로, 두 번째 실행 시 Step 5-6이 FAILED된다 (파일 없음). 멱등성 이슈. 재실행 전 `docker compose down && docker compose up -d`로 환경 리셋 필요. Dashboard에 "환경 리셋" 버튼이 있으면 자동화 가능 (`POST /api/environments/setup`이 재시작을 수행).

#### 5-3: 기술 보고서

**목차 (안):**
1. 서론: 연구 배경, 목표
2. 관련 연구: Atomic Red Team, MITRE Caldera, Infection Monkey 비교
3. 시스템 설계
   - 3.1 전체 아키텍처 (3 서비스)
   - 3.2 Execution Service 설계 (Orchestrator, Docker/VM Executor, Safety Guard)
   - 3.3 Docker/VM 자동 선택 로직
   - 3.4 Safety Guard 규칙 + 검증 (542 bypass 테스트)
4. 구현
   - 4.1 Docker 실행 환경 (attacker/victim, 네트워크 격리)
   - 4.2 VM 실행 환경 (QEMU/KVM, qcow2 overlay)
   - 4.3 API 설계 (12개 엔드포인트, SSE)
   - 4.4 Dashboard
5. 평가
   - 5.1 데모 시나리오 3개 결과
   - 5.2 테스트 커버리지 (822 tests)
   - 5.3 Safety Guard 효과
6. 시뮬레이션 범위와 한계
   - docker exec 직접 실행 vs C2 체인 (업계 표준 근거)
   - step_dependency 미구현 사유
   - VM 동시성 제한 (단일 VM)
7. 결론 및 향후 과제

**각 장의 핵심 내용 가이드:**

| 장 | 분량 | 핵심 내용 | 데이터 소스 |
|----|------|----------|------------|
| 1. 서론 | 1-2쪽 | MITRE ATT&CK 프레임워크의 공격 기법이 4,000건+ → 자동 재연 필요성, LLM 시나리오 생성의 장점 | ATT&CK STIX 통계 |
| 2. 관련 연구 | 2-3쪽 | Atomic Red Team(개별 기법 실행, CLI 기반), Caldera(에이전트 기반 C2), Infection Monkey(자동 전파) vs 본 프로젝트(LLM 생성 + Docker/VM 하이브리드) | 각 프로젝트 GitHub, 논문 |
| 3. 설계 | 3-4쪽 | 이 로드맵의 Section 7 (ADR, 데이터 흐름, Safety Guard 파이프라인)을 학술 형식으로 재구성. **Figure 1: 전체 아키텍처**, **Figure 2: Execution Service 내부 흐름** | 이 문서 |
| 4. 구현 | 4-5쪽 | 코드 줄 수 표(Section 0), Docker 네트워크 토폴로지 그림, QEMU overlay 다이어그램, API 엔드포인트 표 | 실제 코드 |
| 5. 평가 | 3-4쪽 | 데모 시나리오 3개의 **스크린샷**, step별 성공률 표, 실행 시간 측정, Safety Guard 차단 통계 (542 패턴 중 0 우회) | 데모 실행 결과 |
| 6. 한계 | 1-2쪽 | Section 7 "구현하지 않기로 한 것" 기반. 업계 도구 비교 표로 정당화 | 이 문서 |
| 7. 결론 | 1쪽 | 성과 요약 (822 테스트, 3 시나리오, Docker+VM 하이브리드), 향후 과제 (다중 VM, C2 체인, STIX 자동 추출) | — |

**총 분량:** 15-20쪽 (학부연구 기준)

#### 5-4: 시연 영상 + 발표

**영상 구성 (5-7분):**
1. (30초) 시스템 아키텍처 설명
2. (2분) 시나리오 1: Docker 웹 서버 침투 — Dashboard에서 실행, SSE 실시간 관찰
3. (1.5분) 시나리오 2: VM 커널 루트킷 — VM 부팅, insmod 실행, Docker 불가 이유
4. (1분) Safety Guard 데모 — rm -rf /, fork bomb 차단
5. (1분) ATT&CK 히트맵 결과 확인
6. (30초) 마무리

**도구:** OBS Studio 또는 WSL2에서 `asciinema` (터미널 녹화)

---

## 6. 리스크 관리

| 리스크 | 확률 | 영향 | 대응 |
|--------|------|------|------|
| WSL 업데이트로 /dev/kvm 소실 | 중 | 높음 | WSL 버전 고정, TCG 폴백, VM Executor를 인터페이스+문서로 갈음 |
| QEMU 부팅 시간 >30초 | 낮 | 중 | q35 머신 타입 사용, Golden Image 사전 빌드, VM 풀 사전 부팅 |
| Core Service API 지연 | **높음** | 높음 | Mock 기반 독립 개발 유지, Week 13까지 기다림 |
| Core Playbook 형식 불일치 | 중 | 중 | shared/models.py 이미 Pydantic이라 유연, 어댑터로 대응 |
| 메모리 부족 (WSL2 7.6GB) | **낮** | 중 | 실측: 동시 실행 ~2.5GB / 가용 6.3GB (40%). VM에 512MB 할당으로 충분. |

---

## 7. 판단 근거 기록

### 구현하지 않기로 한 것과 이유

| 기능 | 이유 |
|------|------|
| step_dependency | 업계 도구에 없음, expected_output으로 충분, 오버엔지니어링 |
| C2 체인 라우팅 | 16주 학부연구 범위 초과, 에이전트 기반 직접 실행이 업계 표준 |
| ATT&CK Navigator 재구현 | Angular 앱 재구현 불가, 간이 히트맵으로 동일 정보 전달 |
| Vagrant | VirtualBox WSL2 불가, QEMU/KVM이 더 직접적 |
| libvirt | 단일 VM에 과도한 인프라, subprocess+SSH로 충분 |
| VM 풀 (다수 VM 동시 실행) | 메모리 예산: VM 1대=512MB, 3대=1.5GB. 가용 6.3GB에서 Docker까지 감안하면 2대가 한계. 학부연구에서 VM 풀링은 over-engineering. 단일 VM + `_vm_step_lock` 직렬화로 충분. |
| Playbook 사전 컴파일/캐싱 | YAML 파싱 + 변수 치환은 밀리초 단위 작업. 각 실행이 다른 변수(request.variables)를 쓸 수 있어 캐싱 무효화 복잡. 성능 병목이 아님. |
| 정형 출력(JSON) + 다중 행 검증 | `expected_output`을 정규식(`re.search`)으로 단일화한 이유: 대부분의 공격 시뮬레이션 출력은 비정형 텍스트. JSON 파싱은 명령 출력 형식에 대한 가정이 필요. 정규식은 범용적이고 Playbook 작성자에게 유연성을 준다. |
| 태스크 큐 (Celery/RQ 등) | 현재 `run_in_executor(None, orchestrator.execute, request)`로 Python 스레드 풀에 위임한다. 동시 실행 수 = uvicorn 워커의 기본 스레드 풀 크기(~40). 학부연구에서 동시 실행은 최대 2-3건이므로 별도 큐 시스템(Redis, Celery)은 불필요한 인프라. 스케일 아웃이 필요하면 향후 과제로 언급. |
| 실행 이력 DB (SQLite/PostgreSQL) | `data/logs/{exec_id}.json` 파일 + 메모리 dict로 충분. 1000건 이하, 검색 쿼리 없음 (ID 직접 조회만). DB 도입은 16주 범위에서 불필요한 의존성. Phase 5 기술 보고서에 "향후 과제: DB 연동"으로 언급. |

### VM Executor를 QEMU/KVM으로 선택한 근거

**조사 결과 요약:**
- WSL2에서 /dev/kvm 사용 가능 (32 vCPU vmx 플래그, kvm_intel 모듈 로드됨)
- Ubuntu Cloud Image + cloud-init으로 Docker Victim과 동일한 취약 환경 구성 가능
- qcow2 backing file overlay로 스냅샷 초기화 <100ms
- KVM 가속 시 VM 부팅 10-15초 (Golden Image 기반)
- subprocess + SSH가 DockerExecutor와 동일한 패턴으로 구현 가능
- Hello World 커널 모듈로 T1014 (Rootkit) capability 시연 가능

### Docker 네트워크 설계 (docker/docker-compose.yml)

```
attack-net (driver: bridge, internal: true)
├── sim-attacker (10.10.0.2) — nmap, hydra, sqlmap, scapy, curl, wget
└── sim-victim   (10.10.0.3) — SSH(22), HTTP(80), FTP(21), Apache, 약한 비밀번호
```

**WHY 2-컨테이너 (attacker+victim) 구조:**
- 실제 공격 시뮬레이션은 **공격자 → 피해자** 네트워크 통신을 모사해야 한다
- 단일 컨테이너에서는 `nmap 10.10.0.3`이 불가 (자기 자신만 스캔)
- `target: "victim"` vs `target: "attacker"` 라우팅으로 Playbook의 공격 방향을 표현
- 피해자 컨테이너만 취약 서비스(SSH, Apache, FTP)를 실행하고, 공격자는 도구(nmap, hydra)만 보유

**WHY `internal: true`:**
- 게스트 컨테이너가 **호스트 네트워크나 인터넷에 접근할 수 없다**
- 공격 명령 (nmap, curl 등)이 Docker 네트워크 내부에서만 동작
- 실수로 외부 서버에 공격 트래픽을 보내는 것을 물리적으로 차단
- CLAUDE.md 주의사항 #1: "절대 제거 금지"

**WHY 고정 IP (10.10.0.2/3):**
- Playbook의 `{{VICTIM_IP}}`가 정확한 IP로 치환되어야 함
- DHCP를 사용하면 IP가 바뀌어 Playbook이 실패할 수 있음

**`docker-compose` (v1) vs `docker compose` (v2):**
- `docker_executor.py`는 `subprocess` 호출에서 `docker-compose` (하이픈, v1)를 사용한다.
- `Makefile`은 `docker compose` (공백, v2 = Docker CLI 플러그인)를 사용한다.
- 현재 WSL2 Ubuntu에 두 버전 모두 설치되어 있으므로 동작에 문제 없다.
- Docker Compose v1은 deprecated (2023년 EOL). 새 환경에서는 `docker compose` (v2)만 설치될 수 있다. 이 경우 `docker_executor.py`의 `["docker-compose", ...]`를 `["docker", "compose", ...]`로 변경하거나, `docker-compose` → `docker compose` symlink를 설정해야 한다.

**WHY `restart: "no"`:**
- 일회성 실행: 공격 시나리오 종료 후 컨테이너 재시작 불필요
- `cleanup=True` 시 `docker-compose down -v`로 완전 제거
- 재시작 시 이전 상태가 남아있으면 Playbook 결과가 비결정적

**WHY 리소스 제한 (CPU 1, 메모리 512MB):**
- 호스트 보호: fork bomb이나 메모리 leak이 컨테이너 내에서 격리됨
- `no-new-privileges:true`로 setuid 기반 컨테이너→호스트 탈출 방지

### 설계 상수 선택 근거 (ADR: Architecture Decision Records)

다음 개발자가 "이 값은 왜 이렇게 설정했지?"라고 궁금해할 상수와 패턴을 설명한다.

#### WHY FastAPI for Execution Service, Flask for Dashboard

**Execution Service = FastAPI:**
- SSE 스트리밍에 `async def` + `StreamingResponse`가 필요 (server.py:436-504)
- `run_in_executor`로 동기 Docker/VM 코드를 비블로킹으로 실행
- Pydantic 모델을 `response_model`로 자동 검증/직렬화
- 자동 OpenAPI 문서 생성 (export_openapi.py)

**Dashboard = Flask:**
- 순수 HTML 렌더링 + 프록시 역할. async가 필요 없음.
- Jinja2 템플릿이 기본 내장
- 학부연구 수준에서 Flask가 더 간단하고 러닝커브 낮음
- Dashboard의 SSE는 브라우저 EventSource → Flask 프록시 → FastAPI. Flask 자체가 SSE를 생성하지 않음.

#### WHY structlog (JSON 로깅)

**결정:** `structlog`으로 JSON 형식 로깅.

**이유:**
- 키-값 쌍 (`exec_id=a1b2c3d4`, `status=success`)으로 grep/jq 필터링 가능
- `exec_id`를 모든 로그에 자동 첨부하여 실행별 추적
- 프로덕션에서 JSON → ELK/Loki로 수집 가능 (향후 확장성)
- Python 기본 logging은 문자열 포맷팅이라 파싱이 어려움

#### 동시성 모델: threading.Lock (asyncio.Lock 대신)

**결정:** Orchestrator 내부에서 `threading.Lock`을 사용한다.

**이유:** FastAPI는 async이지만, Docker SDK(`docker.from_env()`)와 paramiko는 모두 **동기 블로킹 라이브러리**다. `loop.run_in_executor(None, orchestrator.execute, request)` (server.py:168)로 스레드 풀에 위임하므로, 실제 실행 로직은 워커 스레드에서 돌아간다. asyncio.Lock은 코루틴 전용이라 스레드 안전성을 보장하지 않는다.

**결과:** 모든 공유 상태(`_executions`, `_active_executions`, `_cancelled`)는 `threading.Lock`/`threading.RLock`으로 보호된다.

#### SSH 라이브러리: paramiko (asyncssh 대신)

**결정:** paramiko를 사용한다.

**이유:**
1. `execute_step()`이 이미 `run_in_executor`로 스레드에서 실행되므로, async SSH의 이점이 없다.
2. paramiko는 표준 라이브러리급 안정성 (20년+ 역사, pip 기본 설치).
3. asyncssh는 이벤트 루프 충돌 가능성 존재 (중첩 루프 문제).
4. DockerExecutor의 동기 `docker.exec_run()` 패턴과 일관성 유지.

#### 타임아웃 패턴: 데몬 스레드 + join(timeout)

**결정:** Docker/VM 모두 `threading.Thread(daemon=True)` + `thread.join(timeout)` 패턴을 사용한다.

**이유:** Docker SDK의 `exec_run()`과 paramiko의 `exec_command()`는 네이티브 타임아웃이 불완전하다:
- Docker SDK: `exec_run`에 timeout 파라미터 없음.
- paramiko: `exec_command(timeout=)` 설정해도 서버가 응답하지 않으면 무한 대기할 수 있다.

데몬 스레드 패턴은 호스트 OS에서 타임아웃을 보장한다. 데몬 스레드이므로 메인 프로세스 종료 시 자동 정리된다.

**코드 위치:** `DockerExecutor._exec_with_timeout()` (docker_executor.py:199-225), `VMExecutor._exec_with_timeout()` (vm_executor.py:454-506)

**Docker vs VM 구현 차이:**

| 항목 | DockerExecutor | VMExecutor |
|------|---------------|------------|
| 명령 래핑 | `["timeout", N, "bash", "-c", cmd]` | `timeout N bash -c '{cmd}'` (single-quote escape) |
| 실행 API | `container.exec_run(demux=True)` | `paramiko exec_command(timeout=N+10)` |
| 출력 크기 제한 | 없음 (exec_run이 전체 반환) | `stdout/stderr.read(_MAX_OUTPUT_BYTES)` — 각 1MB |
| 반환값 | `ExecResult(exit_code, (stdout, stderr))` | `(exit_code, stdout_str, stderr_str)` 또는 `None` |
| SSH 오버헤드 | 없음 | 매 step마다 SSH 연결 생성+해제 |

> **왜 매 step마다 새 SSH 연결을 여는가?** step 실행 중 SSH 연결이 끊기면 해당 step만 실패하고, 다음 step은 새 연결로 재시도할 수 있기 때문이다. 연결 풀링은 복잡성 대비 이점이 미미하다 (SSH 연결은 ~100ms).

#### _HOST_TIMEOUT_GRACE = 10초

**이유:** 컨테이너/VM 내부의 `timeout {N}` 명령이 먼저 종료하도록 여유를 준다. 내부 timeout이 N초에 SIGTERM → 2초 뒤 SIGKILL을 보내므로, 호스트는 N+10초를 대기한다. 10초가 충분한 이유: 5초(SIGKILL 여유) + 5초(네트워크/버퍼 지연).

#### _MAX_OUTPUT_BYTES = 1,048,576 (1MB)

**이유:** `exec_run` 출력이 무한하면 Python 메모리가 폭증한다 (예: `cat /dev/urandom`). 1MB는 일반적인 공격 시뮬레이션 출력의 99.9%를 포함하면서도, 동시 실행 10건 × 12 steps = 최대 120MB로 메모리 예산 내에 수렴한다.

#### _MAX_STORED_EXECUTIONS = 1000

**이유:** 메모리 _executions dict가 무한 성장하는 것을 방지한다. 각 ExecutionResult는 ~10-50KB (12 steps 기준). 1000건 × 50KB = 50MB로 Python 프로세스 메모리 예산 내에 수렴. 오래된 완료 결과는 evict 후 `data/logs/{exec_id}.json`에서 읽는다.

**조회 폴백 체인 (get_execution):**
```
get_execution(exec_id)
  ├─ 1) _executions dict 조회 (Lock 내부) → 있으면 deep copy 반환
  └─ 2) load_result_from_file() → data/logs/{exec_id}.json 로드
       ├─ 파일 존재 → model_validate_json → ExecutionResult
       └─ 파일 없음/파싱 실패 → None (404)
```
**주의:** `list_executions()`는 메모리만 반환한다. evict된 항목은 목록에 나타나지 않지만, exec_id를 알면 `GET /api/status/{id}`나 `GET /api/logs/{id}`로 파일에서 조회 가능. Dashboard의 이력 목록에는 최근 1000건만 표시된다.

#### _SSH_BOOT_WAIT_MAX = 60초

**이유:** cloud-init + SSH 서비스 시작에 소요되는 시간:
- Golden Image 사용 시: cloud-init 생략, ~10초면 SSH 가능.
- 최초 부팅(seed.iso 포함) 시: cloud-init 패키지 설치 등으로 30-45초 소요 가능.
- 60초는 TCG 모드(KVM 미사용, 10배 느림)에서도 충분한 여유.
- 이 값은 `_SSH_BOOT_POLL_INTERVAL = 2초` 간격으로 폴링하므로 최대 30회 시도.

#### _QEMU_MEMORY_MB = 512

**이유:** 리소스 버짓 섹션(Section 0) 참조. WSL2 총 7.6GB 중 Docker(~1.2GB) + Python(~150MB) + OS(~500MB) = ~1.85GB 사용. VM에 512MB 할당해도 가용 5.45GB 대비 9.4%. Ubuntu minimal cloud image의 권장 최소는 256MB이지만, 커널 모듈 빌드(`make`)에 여유가 필요하므로 512MB.

#### QEMU 네트워크 `restrict=on`

**이유:** QEMU user networking의 `restrict=on` 옵션은 게스트 VM이 **호스트 및 외부 네트워크에 접근할 수 없게** 한다. `hostfwd`로 SSH만 허용하고, 나머지 아웃바운드 트래픽을 차단한다. Docker의 `internal: true`에 해당하는 VM 격리 장치. 보안 최우선 원칙(CLAUDE.md 주의사항 #1) 준수.

#### QEMU `start_new_session=True`

**이유:** `subprocess.Popen(start_new_session=True)`는 QEMU 프로세스를 새 세션(프로세스 그룹)으로 분리한다. 이렇게 하면:
1. `os.killpg()`로 QEMU + 자식 프로세스를 한 번에 종료할 수 있다.
2. Python 프로세스의 SIGINT(Ctrl+C)가 QEMU에 전파되지 않는다.
3. 부모 프로세스 종료 시 QEMU가 고아 프로세스로 남을 수 있으므로, `stop_environment()`에서 반드시 정리해야 한다.

#### exec_id 정규식 차이: server.py vs vm_pool.py

- **server.py:** `^[a-f0-9\-]{1,64}\Z` — UUID 형식 (16진수 + 하이픈)만 허용. API 경계에서 외부 입력을 방어.
- **vm_pool.py:** `^[A-Za-z0-9_-]{1,64}\Z` — 내부 사용으로 더 넓은 범위 허용 (테스트 편의성).
- 실제 exec_id는 `uuid.uuid4()[:8]`로 생성되므로 양쪽 모두 통과한다.

#### Orchestrator Lock 4종 분리

| Lock | 보호 대상 | 타입 | 이유 |
|------|----------|------|------|
| `_lock` | `_executions` dict, `_cancelled` set | Lock | 빠른 읽기/쓰기, 재진입 불필요 |
| `_env_lock` | Docker 환경 lifecycle + `_active_executions` | RLock | `docker_executor` property + `_acquire/_release`에서 재진입 가능 |
| `_vm_env_lock` | VM 환경 lifecycle + `_active_vm_executions` | RLock | `vm_executor` property + `_acquire/_release`에서 재진입 가능 |
| `_vm_step_lock` | VM step 동시 실행 방지 | RLock | 단일 SSH 세션에서 동시 명령 방지 |

분리 이유: Docker step과 VM step이 독립적으로 실행되므로, 하나의 Lock으로 직렬화하면 불필요한 대기가 발생한다.

#### Executor Lazy Initialization

**결정:** DockerExecutor와 VMExecutor는 `@property`로 lazy-init한다.

```python
@property
def docker_executor(self) -> DockerExecutor:
    with self._env_lock:
        if self._docker_executor is None:
            self._docker_executor = DockerExecutor()  # Docker 데몬 연결
        return self._docker_executor
```

**이유:**
1. 서버 시작 시 Docker 데몬이 미실행이어도 FastAPI가 정상 기동한다.
2. VM 관련 기능을 사용하지 않으면 VMExecutor가 생성되지 않아 리소스 절약.
3. Lock 내부에서 생성하므로 스레드 안전하다.
4. 초기화 실패(DockerError) 시 해당 요청만 실패하고, 서비스 전체가 죽지 않는다.

### 모듈 간 데이터 흐름 (Execution 요청 1건의 전체 경로)

```
[Client/Core Service]
    │ POST /api/execute {"playbook": {...}, "options": {...}}
    ▼
server.py:159 — execute(request)
    │ loop.run_in_executor(server.py:168) → 스레드 풀에서 동기 실행
    ▼
ExecutionOrchestrator.execute(request)  [orchestrator:235]
    │ 1. exec_id 생성: uuid4()[:8] (8자 16진수)
    │    중복 시 최대 100회 재시도, 모두 충돌하면 전체 UUID 사용
    │ 2. RUNNING 결과를 _executions에 저장 (SSE 조회 가능)
    ▼
ExecutionOrchestrator._execute_inner()  [orchestrator:439]
    │
    │── 3. template_resolver.resolve_command(): {{VAR}} 치환
    │      변수 우선순위: request > playbook > DEFAULT_VARIABLES
    │      미해결 변수 → ValueError 예외
    │
    │── 4. 각 step에 대해 selector.select_execution_mode() 호출
    │      + SafetyGuard 사전 검사 (BLOCK될 step은 환경 필요 없음)
    │      → needs_docker / needs_vm 플래그 설정
    │      WHY 사전 검사: 모든 Docker step이 BLOCK이면 Docker 환경을
    │      시작하지 않는다 (불필요한 docker-compose up 방지)
    │
    │── 5. 환경 시작 (레퍼런스 카운팅)
    │      ├─ needs_docker → _acquire_docker_env() → docker-compose up -d
    │      └─ needs_vm → _acquire_vm_env(exec_id) → overlay + QEMU + SSH 대기
    │
    │── 6. 타임아웃 계산
    │      playbook_deadline = monotonic() + options.timeout
    │      per_step_timeout = max(30, timeout // step_count)
    │      WHY max(30): 짧은 Playbook(2 step × 60초)에서 step 타임아웃이
    │      30초 미만으로 떨어지는 것을 방지. 대부분의 명령은 1-5초 소요.
    │
    │── 7. 각 step 순회:
    │      ├─ 취소 확인 (_cancelled set)
    │      ├─ Playbook 전체 타임아웃 확인
    │      ├─ SafetyGuard.check(command, mode) → ALLOW/BLOCK/WARN_VM_ONLY
    │      │   ├─ BLOCK → StepResult(BLOCKED) + continue
    │      │   ├─ WARN_VM_ONLY + Docker → StepResult(BLOCKED) + continue
    │      │   └─ ALLOW or (WARN_VM_ONLY + VM) → 실행 진행
    │      │
    │      ├─ DockerExecutor.execute_step(step, timeout) [mode=docker]
    │      │   └─ container.exec_run(["timeout", N, "bash", "-c", cmd])
    │      │      → (exit_code, stdout, stderr) → StepResult
    │      │
    │      └─ VMExecutor.execute_step(step, timeout) [mode=vm]
    │          └─ SSH exec_command("timeout N bash -c 'cmd'")
    │             → (exit_code, stdout, stderr) → StepResult
    │
    │      ├─ step_timeout = min(per_step_timeout, remaining_time)
    │      │   Docker: 추가로 min(step_timeout, _DOCKER_CLIENT_TIMEOUT - 10 = 290)
    │      │
    │      ├─ expected_output 검증: re.search(pattern, output)
    │      │   ├─ 불일치 → SUCCESS → FAILED 전환 + "출력 검증 실패" 에러
    │      │   └─ 잘못된 정규식 → SUCCESS → FAILED 전환 + "정규식 오류" 에러
    │      │
    │      ├─ 흐름 제어:
    │      │   ├─ BLOCKED → continue (다음 step 진행)
    │      │   ├─ CANCELLED → break (전체 중단)
    │      │   └─ TIMEOUT (전체) → break (전체 중단)
    │      │   ※ BLOCKED step이 있어도 나머지 step은 정상 실행된다
    │      │
    │      └─ _update_running_steps() → SSE가 중간 결과 조회 가능
    │
    │── 8. 환경 정리 (레퍼런스 카운팅, cleanup=True일 때)
    │      ├─ _release_vm_env() → stop_environment → QEMU 종료 + overlay 삭제
    │      └─ _release_docker_env() → docker-compose down -v (마지막 사용자만)
    │
    │── 9. 최종 상태 결정
    │      ├─ _cancelled set에 있으면 → CANCELLED
    │      ├─ 모든 step SUCCESS → SUCCESS
    │      └─ 하나라도 non-SUCCESS → FAILED
    │
    │── 10. 결과 저장
    │      ├─ _executions[exec_id] = ExecutionResult (Lock 내부)
    │      ├─ _persist_result() → data/logs/{exec_id}.json
    │      └─ _evict_old_executions() (>1000건이면 오래된 완료 항목 제거)
    ▼
server.py → JSON 응답 반환 (ExecutionResult)
```

### Orchestrator 공개 인터페이스 (ExecutionOrchestrator)

**파일:** `src/orchestrator/execution_orchestrator.py` (777줄)

```python
class ExecutionOrchestrator:
    _MAX_STORED_EXECUTIONS = 1000

    execute(request: ExecuteRequest) -> ExecutionResult
        # exec_id 생성 (uuid4()[:8], 100회 충돌 재시도 → 전체 UUID 폴백)
        # RUNNING 저장 → _execute_inner() → 최종 결과 저장
        # 예외 발생 시 RUNNING → FAILED 안전 전환 (안전장치)
        # 반환: ExecutionResult (성공 또는 실패, 항상 반환)

    get_execution(exec_id: str) -> Optional[ExecutionResult]
        # 1) _executions dict (Lock 내부, deep copy)
        # 2) load_result_from_file() (evict된 항목 폴백)
        # 없으면 None

    cancel_execution(exec_id: str) -> Optional[str]
        # RUNNING → _cancelled set 추가 → "ok"
        # non-RUNNING → "completed"
        # 미존재 → None

    list_executions() -> list[ExecutionResult]
        # 메모리 _executions 전체를 deep copy로 반환
        # evict된 항목 미포함 (최대 1000건)
```

**exec_id 생성 규칙:**
- 정상: `uuid.uuid4()[:8]` → `"a1b2c3d4"` (8자 16진수)
- 충돌: 최대 100회 재시도 후, 전체 `str(uuid.uuid4())` 사용 → 36자 (`xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx`)
- server.py의 `_EXEC_ID_RE = r"^[a-f0-9\-]{1,64}\Z"`이 양쪽 모두 허용

### Orchestrator 유틸리티 메서드

**`load_playbook_from_yaml(path: str) -> Playbook`** (static method):
- `yaml.safe_load()`로 YAML 파싱 → dict가 아니면 `ValueError`
- `Playbook(**data)` → Pydantic model_validator가 `scenario_name→scenario`, `steps→tests` 자동 매핑
- Phase 4의 `POST /api/playbooks/{filename}/execute`에서 사용
- **보안 주의:** 호출자가 path 검증(경로 순회 방어)을 해야 한다

**`load_result_from_file(exec_id: str) -> Optional[ExecutionResult]`** (class method):
- `data/logs/{exec_id}.json` 파일에서 `ExecutionResult.model_validate_json()`으로 로드
- evict된 오래된 결과를 복원하는 데 사용 (`get_execution()`의 폴백 체인 2단계)
- 파일 없음 또는 파싱 실패 시 `None` 반환

### Orchestrator 동시성 모델 (중요)

**질문: 두 클라이언트가 동시에 POST /api/execute를 호출하면 어떻게 되는가?**

```
Thread-1: execute(Playbook A) ───────────────────────→
Thread-2:      execute(Playbook B) ──────────────────→

_env_lock:  [acquire]────[release]  [acquire]─ ...
            ↑ start env             ↑ already running, skip

_active_executions: 0 → 1                     1 → 2
                         Thread-1 done: 2 → 1 (cleanup 보류)
                                   Thread-2 done: 1 → 0 (cleanup 실행)
```

**핵심 규칙:**
1. **Docker 환경은 공유:** 두 실행이 동시에 같은 attacker/victim 컨테이너를 사용한다. `_active_executions` 레퍼런스 카운팅으로 마지막 사용자가 cleanup한다.
2. **VM 환경은 직렬:** `_vm_step_lock` (RLock)으로 VM step을 직렬화한다. 이유: 단일 QEMU 프로세스 + 단일 SSH 세션에서 동시 명령 실행 시 출력이 뒤섞인다.
3. **Docker + VM 동시 가능:** `_env_lock`(Docker)과 `_vm_env_lock`(VM)이 분리되어 있으므로, Docker step과 VM step은 병행 가능.
4. **Cleanup 안전성:** `cleanup=True`여도 `_active_executions > 0`이면 환경을 정리하지 않는다. 마지막 사용자가 나갈 때만 정리.
5. **외부 setup/teardown:** `POST /api/environments/setup`은 `_acquire_docker_env()`로 레퍼런스를 1 증가시킨다. `DELETE /api/environments/{id}`는 `_active_executions > 1`이면 409 거부. 1인 이유: setup 자신의 참조(1)를 제외한 활성 실행이 있다는 뜻.
6. **RUNNING 상태 안전장치:** `execute()`는 `_execute_inner()`를 try/except로 감싼다. 예기치 않은 예외 발생 시 RUNNING → FAILED로 전환하여, RUNNING 상태에서 영구적으로 멈추는 것을 방지한다.
7. **VM setup 실패 시 graceful degradation:** VM 환경 시작 실패 시 `needs_vm = False`로 전환하고, VM step들은 "VM 환경이 실행 중이 아님" FAILED로 처리. **Docker step은 정상 실행 계속.** Docker setup 실패 시에는 전체 실행을 즉시 FAILED로 종료한다 (Docker가 기본 환경이므로). 이 비대칭성은 의도적이다: VM은 보조 환경.
8. **teardown phantom reference 방지:** `teardown_environment()`에서 `_active_executions -= 1` 후 `stop_environment()`가 실패하면, 감소 전 값(`prev_count > 0`)인 경우에만 롤백한다. 이미 0이었으면 롤백하지 않아 음수 참조를 방지.
9. **evict 대상 제한:** `_evict_old_executions()`는 RUNNING 상태를 절대 제거하지 않는다. SSE 스트리밍 중인 실행이 evict되어 "실행 ID를 찾을 수 없음" 에러가 발생하는 것을 방지.

**혼합 Playbook (Docker + VM step 인터리빙):**
단일 실행 내에서 Docker step과 VM step이 혼재할 수 있다. 실행 순서:
```
Step 1 [T1059 → Docker]: docker exec로 실행
Step 2 [T1014 → VM]:     _vm_step_lock 획득 → SSH 실행 → lock 해제
Step 3 [T1082 → Docker]: docker exec로 실행 (VM lock 불필요)
```
- 단일 실행 내에서는 step이 **순차 실행**된다 (동시 실행 없음)
- Docker/VM 전환 시 오버헤드는 없다 (환경은 이미 시작됨)
- `_vm_step_lock`은 **다른 실행**(다른 스레드)의 VM step과의 직렬화용

**Docker step 실행 격리:**
동일 컨테이너에서 두 명령이 동시에 `docker exec`될 수 있다. 이는 의도적:
- 각 `exec_run()`은 독립적인 프로세스를 생성한다.
- 파일시스템은 공유되므로, Step A의 결과가 Step B에 영향을 줄 수 있다 — 이것이 Playbook step 순서가 중요한 이유다.
- `cleanup=True` 시 `docker-compose down -v`로 볼륨까지 삭제하여 다음 실행에 영향을 제거한다.

### DockerExecutor 인터페이스 상세

**파일:** `src/docker_executor/docker_executor.py` (242줄)

```python
class DockerExecutor:
    # 생성자: Docker 데몬 연결 (docker.from_env), ping 확인
    # 실패 시 DockerError 발생 (데몬 미실행)

    is_environment_running() -> bool
        # sim-attacker, sim-victim 모두 status="running"인지 확인
        # docker.errors.NotFound → False

    start_environment() -> None
        # subprocess: docker-compose up -d (cwd=docker/)
        # 10초간 1초 간격 polling → 타임아웃 시 DockerError
        # 실패 시 DockerError("docker-compose up 실패")

    stop_environment() -> None
        # subprocess: docker-compose down -v
        # 실패해도 경고 로그만 (graceful degradation)

    execute_step(step: TestStep, timeout: int = 60) -> StepResult
        # timeout을 max(1, min(timeout, 290))로 제한 (_DOCKER_CLIENT_TIMEOUT - 10)
        # container.exec_run(["timeout", N, "bash", "-c", cmd], demux=True)
        # exit_code 0 → SUCCESS, 124 → TIMEOUT, 그 외 → FAILED
        # stdout/stderr 각각 1MB 상한
```

**핵심 상수:**
- `ATTACKER_CONTAINER = "sim-attacker"`, `VICTIM_CONTAINER = "sim-victim"` — docker-compose.yml의 container_name과 일치
- `_DOCKER_CLIENT_TIMEOUT = 300` — Docker API 소켓 타임아웃
- `_MAX_OUTPUT_BYTES = 1_048_576` — 출력 크기 제한 (VMExecutor와 동일)
- `_HOST_TIMEOUT_GRACE = 10` — 데몬 스레드 join 여유 (VMExecutor와 동일)

**target → container 매핑:**
- `"victim"` → `sim-victim` (10.10.0.3)
- `"attacker"` → `sim-attacker` (10.10.0.2)
- 그 외 → `ValueError` (Pydantic Literal이 이미 방어하지만 이중 방어)

### VMPool 인터페이스 상세

**파일:** `src/vm_executor/vm_pool.py` (~190줄)

```python
class VMPool:
    # 생성자: vm_dir 경로 (기본값: execution-service/vm/)
    # 내부 속성: _golden_image, _overlay_dir, _seed_iso, _user_data

    is_qemu_available() -> bool       # shutil.which("qemu-system-x86_64")
    is_golden_image_ready() -> bool   # Golden Image 파일 존재 확인
    ensure_directories() -> None      # vm/ + vm/overlays/ 디렉토리 생성

    create_overlay(exec_id) -> Path   # qemu-img create -b → overlay 경로 반환
        # exec_id 형식 검증 → Golden Image 존재 확인 → qemu-img create 실행
        # 기존 overlay 파일 있으면 삭제 후 재생성
        # 실패: VMError (Golden Image 없음), VMSnapshotError (생성 실패), VMError (qemu-img 미설치)

    remove_overlay(overlay_path) -> None  # 파일 삭제 (실패 시 경고 로그만)
    list_overlays() -> list[Path]         # overlays/*.qcow2 목록
    cleanup_all_overlays() -> int         # 전체 overlay 삭제, 삭제 수 반환
    get_golden_image_info() -> dict|None  # qemu-img info --output=json
```

**핵심 상수:**
- `_VM_DIR = execution-service/vm/` — Golden Image, seed.iso 위치
- `_GOLDEN_IMAGE_NAME = "victim-golden.qcow2"`
- `_OVERLAY_DIR_NAME = "overlays"` — overlay 저장 하위 디렉토리
- `_EXEC_ID_RE = r"^[A-Za-z0-9_-]{1,64}\Z"` — 파일명 안전성 검증

### SafetyGuard 인터페이스 상세

**파일:** `src/common/safety_guard.py` (1,185줄)

```python
class SafetyGuard:
    def check(self, command: str, execution_mode: str = "docker") -> SafetyResult:
        """명령어를 검증한다.

        Args:
            command: 실행할 명령어 (쉘 구분자 포함 가능).
            execution_mode: "docker" 또는 "vm".

        Returns:
            SafetyResult:
                verdict: CommandVerdict.ALLOW | BLOCK | WARN_VM_ONLY
                reason: 차단/경고 사유 (ALLOW이면 빈 문자열)
                matched_pattern: 매칭된 위험 패턴 (ALLOW이면 빈 문자열)
        """
```

**사전 처리 (check 진입 시):**
- `\<newline>` 제거 (bash line continuation 우회 방지)
- `\x00` (null byte) 제거 (패턴 매칭 우회 방지)
- 전체 명령어 원문도 세그먼트 목록에 추가 (fork bomb은 분리 전 문자열에서 매칭)

**검사 파이프라인 (순서 중요):**
1. 명령어를 쉘 구분자(`;`, `&&`, `||`, `|`, 개행)로 분리
2. 서브쉘 추출: `$(...)`, 백틱 `\`...\`` → 재귀적으로 분리
3. 간접 실행 패턴 탐지: `base64 -d | bash`, `eval $VAR`, `bash -c $VAR`
4. 각 세그먼트에 대해:
   - 경로 정규화 (이중 슬래시, `/.//` 등 제거)
   - 절대 차단 패턴 매칭 (rm -rf /, mkfs, fork bomb 등)
   - VM 전용 명령 매칭 (insmod, modprobe, rmmod, kexec, /dev/mem 등) — **Docker 모드일 때만**
5. 하나라도 BLOCK → 전체 BLOCK (최강 승)
6. VM_ONLY 있으면 → WARN_VM_ONLY (VM 모드에서는 검사 자체를 건너뜀 → ALLOW)
7. 나머지 → ALLOW

**추가 공개 메서드:** `validate_or_raise(command, execution_mode)` — `check()` 후 BLOCK이면 `SecurityError` 발생. Orchestrator는 미사용 (직접 `check()` 호출).

**다층 방어 아키텍처 (Defense-in-Depth):**

SafetyGuard는 단순 문자열 매칭이 아닌, 쉘 구문 분석에 기반한 다층 방어를 수행한다:

```
[입력 명령어]
    │
    ▼ Layer 1: 간접 실행 탐지
    │  base64 -d | bash, eval $VAR, bash -c $VAR → 즉시 BLOCK
    │
    ▼ Layer 2: 명령어 분리
    │  ;, &&, ||, |, 개행으로 분리
    │  $(...), `...`, <(...) 서브쉘 재귀 추출
    │
    ▼ Layer 3: 난독화 제거
    │  r\m → rm, r""m → rm, $'\x72\x6d' → rm
    │  빈 따옴표, 백슬래시 이스케이프, ANSI-C 해석
    │
    ▼ Layer 4: 경로 정규화
    │  // → /, /./ → /, /../ → 상위 디렉토리
    │  ~user/ → /home/user/, {bin,sbin} → 중괄호 확장
    │
    ▼ Layer 5: 서브쉘 명령 해석
    │  $(echo rm) -rf / → rm -rf /
    │  `printf '%s' mkfs` → mkfs
    │
    ▼ Layer 6: 명령어 이름 추출
    │  sudo env nice -n 10 /usr/bin/rm → rm
    │  50+개 prefix 명령 건너뛰기 (sudo, env, nice, strace, timeout...)
    │  플래그 인자 소비 처리 (-u USER, --signal TERM 등)
    │
    ▼ Layer 7: 위험 패턴 매칭 (11개 검사 함수)
    │  _check_rm_danger: recursive 플래그 + 시스템 경로 조합 검사
    │  _check_dd_danger: of=/dev/sd* 블록 디바이스 검사
    │  _check_fork_bomb: 5가지 패턴 (클래식, 일반 함수, while, perl, python)
    │  _check_chmod_danger: 777 / 또는 setuid/setgid 위험 검사
    │  _check_shred_danger: 블록 디바이스/시스템 파일 대상 검사
    │  _check_find_danger: find / -exec rm 등 재귀 삭제 패턴
    │  _check_redirect_danger: >/>> 로 시스템 파일 덮어쓰기
    │  _check_disk_tool_danger: mkfs, fdisk, parted 등 디스크 도구
    │  _check_chown_danger: 시스템 경로 소유권 변경
    │  _check_truncate_danger: 시스템 파일 truncate
    │  _check_tee_danger: tee로 시스템 파일 쓰기
    │
    ▼ Layer 8: VM 전용 명령
    │  insmod, modprobe, rmmod, kexec → WARN_VM_ONLY
    │
    ▼ 최종 결과: BLOCK > WARN_VM_ONLY > ALLOW
```

**WHY 이렇게 복잡한가:** 공격 시뮬레이션은 본질적으로 위험한 명령어를 다룬다. 공격자가 의도적으로 우회할 수 있는 방법(따옴표 삽입, 서브쉘 래핑, 경로 변형)을 미리 방어해야 한다. 542개의 bypass 테스트 패턴이 이 복잡성을 정당화한다.

**주의:** SafetyGuard는 **stateless**하다. 각 호출은 독립적이며 이전 검사 결과를 기억하지 않는다. 스레드 안전하므로 Orchestrator에서 Lock 없이 호출 가능하다.

### 확장 가이드: 새 기능 추가 방법

#### VM 필수 Technique 추가

**파일:** `src/orchestrator/selector.py:10-16`

```python
VM_REQUIRED_TECHNIQUES: set[str] = {
    "T1068", "T1542", "T1014", "T1599", "T1601",
    "T1546",  # ← 추가 예시: Event Triggered Execution (드라이버 로드)
}
```
서브기법(T1546.003 등)은 자동으로 베이스 ID(T1546)와 비교된다 (selector.py:54 `technique.split(".")[0]`).

#### Safety Guard 차단 패턴 추가

**방법 1: 기존 함수 확장** — `safety_guard.py` 내 `_check_*` 함수에 패턴 추가.

**방법 2: 새 검사 함수** — 새 명령어 유형에 대한 `_check_NEW_danger()` 함수를 작성하고, `SafetyGuard.check()` 내부의 검사 파이프라인에 등록.

**테스트:** `tests/unit/test_safety_guard_bypass.py`에 bypass 패턴을 추가하여 우회 방지 확인. 패턴 형식:
```python
("위험 명령 설명", "rm -rf /", CommandVerdict.BLOCK),
("우회 시도 설명", "r\\m -r\\f /", CommandVerdict.BLOCK),
```

#### 새 Playbook 작성

1. `data/playbooks/` 에 YAML 파일 생성
2. `docs/playbook-variable-guide.md` 참조하여 {{VAR}} 사용
3. `expected_output` 패턴은 `re.search()` 정규식
4. `execution_mode` 필드로 Docker/VM 명시 가능

#### 새 Executor 타입 추가 (예: Cloud VM)

1. `src/cloud_executor/cloud_executor.py` 작성
   - 필수 인터페이스: `start_environment()`, `stop_environment()`, `is_environment_running()`, `execute_step(step, timeout) -> StepResult`
   - DockerExecutor/VMExecutor와 동일한 시그니처 유지
2. `shared/models.py`의 `ExecutionMode`에 `CLOUD = "cloud"` 추가
3. `src/orchestrator/selector.py`에 Cloud 선택 조건 추가
4. `execution_orchestrator.py`에 `_cloud_executor` lazy property + Lock + 레퍼런스 카운팅 추가
5. 라우팅 분기: `elif mode == ExecutionMode.CLOUD:` 블록 추가
6. 테스트: mock 기반 unit 테스트 작성 (DockerExecutor 테스트 패턴 참조)

#### 새 API 엔드포인트 추가

1. `src/api/server.py`에 route 추가 (FastAPI 데코레이터)
2. 비즈니스 로직은 Orchestrator에 위임 (server.py는 얇은 어댑터)
3. `tests/unit/test_api_server.py`에 테스트 추가
4. `scripts/export_openapi.py` 재실행 → OpenAPI JSON 갱신

### 테스트 인프라스트럭처

**pytest.ini (execution-service/pytest.ini):**
```ini
[pytest]
pythonpath = ..          # 프로젝트 루트를 sys.path에 추가 → import shared.* 가능
testpaths = tests
timeout = 120            # 테스트당 120초 타임아웃
timeout_method = thread  # 스레드 기반 타임아웃 (subprocess 테스트 호환)
asyncio_mode = auto      # async def test_* 자동 탐지
markers =
    integration: 실제 Docker 환경이 필요한 통합 테스트
```

> **중요:** 테스트는 반드시 `execution-service/` 디렉토리에서 실행해야 한다. `pythonpath = ..`이 프로젝트 루트(`~/attack-simulator/`)를 가리키므로, 프로젝트 루트에서 `pytest execution-service/tests/`를 실행하면 경로가 꼬인다.

**테스트 파일의 import 패턴:**
```python
# 모든 테스트 파일의 상단에 공통으로 존재
PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))    # src/ 모듈 임포트
sys.path.insert(0, str(PROJECT_ROOT.parent))     # shared/ 모듈 임포트
```
> `conftest.py`가 아닌 각 테스트 파일에서 직접 경로를 설정한다. 이유: 초기 개발 시 단일 파일 단위 실행이 가능하도록.

**테스트 실행:**
```bash
cd execution-service

# 전체 유닛 테스트 (806개, ~5초)
python -m pytest tests/unit/ -q

# 특정 모듈만
python -m pytest tests/unit/test_vm_executor.py -q

# 통합 테스트 (Docker 데몬 필요, 16개, ~30초)
sudo service docker start
python -m pytest tests/integration/ -q

# 커버리지
python -m pytest tests/unit/ --cov=src --cov-report=term-missing
```

**테스트 전략:**
- 모든 외부 의존성(Docker SDK, paramiko, subprocess)은 mock으로 대체
- `unittest.mock.patch`로 클래스/함수 레벨 모킹
- `MagicMock(spec=ClassName)`으로 인터페이스 계약 검증
- `TestStep(technique="T1059", command="whoami", target="victim")` 팩토리로 테스트 데이터 생성

**mock 패턴 예시 (VMExecutor 테스트):**
```python
@patch("vm_executor.vm_executor.paramiko.SSHClient")
@patch("vm_executor.vm_executor.subprocess.Popen")
def test_execute_step_success(self, mock_popen, mock_ssh_class):
    # QEMU 프로세스 mock
    mock_process = MagicMock()
    mock_process.poll.return_value = None  # 실행 중
    mock_popen.return_value = mock_process

    # SSH mock
    mock_client = MagicMock()
    mock_stdout = MagicMock()
    mock_stdout.read.return_value = b"root"
    mock_stdout.recv_exit_status.return_value = 0
    mock_stderr = MagicMock()
    mock_stderr.read.return_value = b""
    mock_client.exec_command.return_value = (MagicMock(), mock_stdout, mock_stderr)
    mock_ssh_class.return_value = mock_client

    executor = VMExecutor()
    executor._qemu_process = mock_process
    step = TestStep(technique="T1059", command="whoami", target="victim")
    result = executor.execute_step(step, timeout=30)

    assert result.status == ExecutionStatus.SUCCESS
    assert result.output == "root"
```

**통합 테스트 (Docker 실환경):**
- `conftest.py`에서 `@pytest.fixture(scope="session")`로 Docker 환경 1회 시작
- 각 테스트는 독립적인 명령 실행 (컨테이너 공유)
- `@pytest.mark.skipif(not docker_available())` 데코레이터로 CI 환경 대응

### 에러 처리 시나리오 총정리

개발자가 예외 상황별로 시스템이 어떻게 동작하는지 확인할 수 있도록 정리한다.

#### Docker 환경 에러

| 시나리오 | 발생 지점 | 동작 | 코드 위치 |
|----------|----------|------|----------|
| Docker 데몬 미실행 | `DockerExecutor.__init__()` | `DockerError` 발생 → Orchestrator lazy init 실패 → step 전체 FAILED | docker_executor.py:36-41 |
| docker-compose up 실패 | `start_environment()` | `DockerError` → SETUP step FAILED 추가 → 전체 FAILED | docker_executor.py:58-61, orchestrator:457-487 |
| 컨테이너 중간 종료 | `execute_step()` 내 `containers.get()` | `docker.errors.NotFound` → StepResult(FAILED, "컨테이너를 찾을 수 없음") | docker_executor.py:178-187 |
| docker exec 타임아웃 | `_exec_with_timeout()` | 데몬 스레드 join 실패 → `None` 반환 → StepResult(TIMEOUT) | docker_executor.py:199-225 |
| docker-compose down 실패 | `stop_environment()` | 경고 로그만 남기고 진행 (graceful degradation) | docker_executor.py:87-101 |

#### VM 환경 에러

| 시나리오 | 발생 지점 | 동작 | 코드 위치 |
|----------|----------|------|----------|
| Golden Image 없음 | `create_overlay()` | `VMError` → SETUP step FAILED 추가, needs_vm=False로 전환 | vm_pool.py:89-93, orchestrator:490-505 |
| qemu-img 바이너리 없음 | `create_overlay()` | `VMError("qemu-img 바이너리를 찾을 수 없음")` | vm_pool.py:123-127 |
| QEMU 즉시 종료 | `_start_qemu()` | 0.5초 대기 후 poll → `VMError("QEMU 즉시 종료")` + overlay 삭제 | vm_executor.py:365-369 |
| SSH 대기 타임아웃 | `_wait_for_ssh()` | `VMBootTimeout` → `stop_environment()` 호출 → overlay 삭제 | vm_executor.py:405-430 |
| SSH 연결 실패 (실행 중) | `execute_step()` | `paramiko.SSHException` → StepResult(FAILED, "SSH 연결 실패") | vm_executor.py:315-324 |
| QEMU 프로세스 사망 (실행 중) | `execute_step()` | `poll() is not None` → StepResult(FAILED, "VM이 실행 중이 아님") | vm_executor.py:257-266 |
| VM 시작 실패 후 Docker step | orchestrator | VM SETUP FAILED → needs_vm=False, Docker step은 정상 진행 | orchestrator:493-505 |

#### Orchestrator 레벨 에러

| 시나리오 | 동작 | 코드 위치 |
|----------|------|----------|
| 미해결 템플릿 변수 | `ValueError` 발생 → `execute()` catch → FAILED + persist | orchestrator:349, 272-292 |
| Playbook 전체 타임아웃 | 남은 step에 TIMEOUT StepResult 추가 후 break | orchestrator:537-555 |
| 사용자 취소 (`DELETE /api/executions/{id}`) | `_cancelled` set 확인 → CANCELLED StepResult + break | orchestrator:522-535 |
| 메모리 eviction | >1000건 시 오래된 완료 항목 삭제, 파일 저장소에서 조회 가능 | orchestrator:140-161 |
| 결과 파일 저장 실패 | 경고 로그만 남기고 API 응답에는 영향 없음 | orchestrator:725-737 |
| expected_output 정규식 오류 | `re.error` → StepResult(FAILED, "정규식 오류: {e}") | orchestrator:657-666 |
| expected_output 불일치 | SUCCESS → FAILED 전환 + "패턴 매칭 실패" 에러 | orchestrator:642-656 |

#### SSE 스트리밍 에러

| 시나리오 | 동작 | 코드 위치 |
|----------|------|----------|
| 존재하지 않는 exec_id | `error` 이벤트 전송 후 종료 | server.py:452-454 |
| 10분 초과 | `timeout` 이벤트 전송 후 종료 (_SSE_MAX_ITERATIONS=600) | server.py:494 |
| 실행 완료 (어떤 상태든) | RUNNING이 아니면 `done` 이벤트 전송 후 종료 | server.py:440 (event_generator) |

---

## 8. 주차별 체크리스트 (자기 검증용)

### Phase 1 완료 기준 (Week 4)
- [x] `data/logs/{exec_id}.json` 자동 저장 동작 (2026-02-24, 7 테스트 + 실행 검증)
- [x] 통합 테스트 전부 그린 (14/14 확인, 2026-02-24)
- [x] 유닛 테스트 전부 그린 (719개, 2026-02-24)
- [x] Playbook v3.1 실행 시 13/13 SUCCESS (2026-02-24)
- [x] v3.1의 Step 7이 두 번째 실행에서 정직하게 FAILED 보고 (멱등성 검증 성공)
- [x] git commit 완료 (5개 논리적 커밋, 임시 파일 정리)
- [x] progress 기록 업데이트

### Phase 2 완료 기준 (Week 7)
- [x] `sudo usermod -aG kvm $USER` 완료, `/dev/kvm` 접근 가능 — `make vm-readiness` 통과 (2026-02-26)
- [x] QEMU VM이 <15초에 부팅되고 SSH 접속 가능 — `week7-20260226T074016Z-summary.json` (`boot_seconds=9`, `ssh_ready=true`)
- [x] `insmod hello.ko` → `lsmod | grep hello` 성공 — `week7-20260226T074016Z-summary.json` (`insmod_hello_ko=true`)
- [x] VMExecutor.execute_step()이 StepResult 반환 — 코드 구현 완료 (`vm_executor.py:238-334`), 47 unit 테스트 통과
- [x] Orchestrator가 `execution_mode: vm` step을 VM에서 실행 — `_vm_step_lock` 보호, 3 라우팅 테스트 통과
- [ ] VM 전용 Playbook (T1014) 실행 성공 — **실환경 증적 미수집**
- [x] Unit 테스트 20개 이상 통과 — **47개** 통과 (목표 20개 대비 235%)

### Phase 3 완료 기준 (Week 9)
- [x] Core Service Playbook 형식 호환성 확인 — `shared/models.py` validator로 `scenario_name/steps/execution_mode` 자동 매핑 (6 테스트)
- [x] OpenAPI 스펙 Core 팀에 공유 — `make openapi-exec` → `data/openapi/execution-service-openapi.json`
- [x] 에러 응답에 필드별 상세 메시지 — `server.py:113-140`, 422 → `{field, message, type}` 배열
- [x] Core mock payload 3종 회귀 테스트 고정 (legacy/modern/mixed) — `tests/unit/test_core_compat.py` 추가, 3/3 통과

**Core mock payload 3종 상세 (테스트에 고정할 JSON):**

```python
# tests/unit/test_core_compat.py에 고정된 테스트 데이터

# 1) Legacy 형식 — Core Service가 현재 보내는 형식 (scenario_name, steps, 루트 timeout)
LEGACY_PAYLOAD = {
    "playbook": {
        "scenario_name": "Legacy Recon",        # → scenario로 매핑
        "steps": [                              # → tests로 매핑
            {"technique": "T1059", "command": "whoami", "target": "victim"}
        ]
    },
    "timeout": 120,                             # → options.timeout으로 매핑
    "cleanup": False,                           # → options.cleanup으로 매핑
}

# 2) Modern 형식 — Execution Service 네이티브 형식
MODERN_PAYLOAD = {
    "playbook": {
        "scenario": "Modern Recon",
        "tests": [
            {"technique": "T1059", "command": "whoami", "target": "victim",
             "execution_mode": "docker", "expected_output": "root"}
        ],
        "variables": {"CUSTOM_VAR": "test"}
    },
    "options": {"timeout": 120, "cleanup": true},
    "variables": {"VICTIM_IP": "10.10.0.99"},
}

# 3) Mixed 형식 — Legacy 필드 + Modern 필드 혼재 (전환기 대응)
MIXED_PAYLOAD = {
    "playbook": {
        "scenario_name": "Mixed Attack",        # legacy 필드
        "tests": [                              # modern 필드
            {"technique": "T1059", "command": "whoami", "target": "victim"}
        ]
    },
    "execution_mode": "docker_only",            # legacy: mode 미지정 step에 docker 적용 ("docker"도 동일)
    "options": {"timeout": 60},                 # modern 옵션
}
```

**검증 항목:**
- Legacy: `scenario_name → scenario`, `steps → tests`, 루트 `timeout → options.timeout`
- Modern: 모든 필드 그대로 통과, variables 적용
- Mixed: `scenario_name` 매핑 + `execution_mode: docker_only` → mode 미지정 step에 `execution_mode=docker` 적용 (이미 명시된 step은 유지)

### Phase 4 완료 기준 (Week 12)
- [x] Dashboard에서 Playbook 실행 이력 조회 가능
- [x] 실행 상세 (step별 결과) 표시
- [x] SSE 실시간 로그 스트리밍 동작
- [x] ATT&CK 히트맵 표시

### Phase 5 완료 기준 (Week 16)
- [x] E2E 파이프라인 (Core → Execution → Dashboard) 동작 — `make phase5-gate` 기준 E2E/ Core pipeline/ Dashboard assertions 통과
- [x] 데모 시나리오 1: v3.1 Docker 웹 서버 침투 — 12/13 SUCCESS, SSE 실시간 갱신 확인, 히트맵 12기법 표시
- [x] 데모 시나리오 2: VM 커널 루트킷 — 4/4 SUCCESS, insmod+lsmod+dmesg 출력 확인
- [x] 데모 시나리오 3: 랜섬웨어 — 10 SUCCESS, Safety Guard 차단(BLOCKED) 1건 이상
- [ ] 기술 보고서 제출 — 7장 구조 (서론~결론), 데모 결과 스크린샷 포함
- [ ] 시연 영상 촬영 — 5-7분, 3개 시나리오 + Safety Guard 데모 + 히트맵

> 2026-03-21 검증 기준:
> - `make phase5-gate` 통과
> - `make juice-shop-live-safe` 통과
> - `make vm-live-safe` 통과
> - `make ransomware-live-safe` 통과
> 남은 공식 미완료 항목은 기술 보고서와 시연 영상이다.

---

## 9. 다음 개발자를 위한 즉시 시작 가이드

> 이 섹션은 팀장이 부재해도 다음 작업자가 즉시 개발을 시작할 수 있도록 작성되었다.

### 9.1 환경 세팅 (1회)

> **중요:** 모든 명령은 프로젝트 루트 `~/attack-simulator` 기준이다. 특별히 `cd`가 명시된 경우에만 디렉토리를 이동하라.

```bash
# 1) 프로젝트 클론 + 가상환경 (프로젝트 루트에서)
cd ~/attack-simulator
python3 -m venv .venv && source .venv/bin/activate
pip install -r execution-service/requirements.txt
# 개발 도구가 필요하면: pip install -r requirements-dev.txt

# 2) Docker 데몬 시작
sudo service docker start          # WSL2 (systemd 없는 환경)
# 또는: sudo systemctl start docker  # 일반 Linux (systemd 환경)
docker info > /dev/null 2>&1 && echo "Docker OK" || echo "Docker 데몬 미시작"

# 3) Docker 환경 빌드 (프로젝트 루트에서)
cd execution-service/docker && docker compose build && cd ../..

# 4) 테스트 실행으로 환경 검증 (프로젝트 루트에서)
cd execution-service && python -m pytest tests/unit/ -q && cd ..
# 예상: 806 passed

# 5) Execution Service 시작 (프로젝트 루트에서)
cd execution-service && uvicorn src.api.server:app --host 0.0.0.0 --port 5001
# http://localhost:5001/health 에서 {"status":"ok"} 확인
# Ctrl+C로 종료 후: cd ..

# 6) Dashboard 시작 (별도 터미널, 프로젝트 루트에서)
cd dashboard && pip install -r requirements.txt && python app.py
# http://localhost:8080 에서 Dashboard 확인
# 주의: Dashboard는 Execution Service(5001)가 실행 중이어야 정상 동작
# 기본적으로 http://localhost:5001 에 연결함 (EXECUTION_API_BASE 환경변수로 변경 가능)

# 7) VM 환경 점검 (Phase 2 관련 작업 시, 프로젝트 루트에서)
make vm-readiness
# /dev/kvm 존재 + qemu-system-x86_64 사용 가능 여부 확인
```

**execution-service/requirements.txt 전체 내용:**
```
fastapi==0.108.0          # 웹 프레임워크 (async + Pydantic + OpenAPI)
uvicorn[standard]==0.25.0 # ASGI 서버 (uvloop + httptools)
docker==7.0.0             # Docker SDK for Python
pydantic>=2.0.0           # 데이터 모델 + 유효성 검증
httpx>=0.25.0             # 비동기 HTTP 클라이언트 (Core Service 통합용)
PyYAML==6.0.1             # Playbook YAML 파싱
structlog>=23.0.0         # 구조화 JSON 로깅
paramiko>=3.0.0           # SSH 클라이언트 (VM Executor용)
pytest==7.4.3             # 테스트 프레임워크
pytest-asyncio>=0.23.0    # async 테스트 지원
```

> `python-vagrant`는 사용하지 않는다 (CLAUDE.md에 기재되어 있지만, VM Executor가 QEMU/KVM 직접 제어로 전환되었으므로 불필요).

**예외 계층 (shared/exceptions.py, 91줄):**

Execution Service에서 사용하는 예외만 발췌:
```
SimulatorException (Base)
├── ExecutionError
│   ├── ExecutionServiceUnavailable  ← Orchestrator: Docker/VM 환경 미가용
│   ├── ExecutionServiceTimeout      ← Step 실행 시간 초과
│   └── ExecutionServiceError        ← 일반 실행 오류
├── DockerError                      ← server.py에서 503으로 변환
│   ├── DockerImageNotFound
│   └── DockerNetworkError
├── VMError                          ← server.py에서 503으로 변환
│   ├── VMPoolExhausted
│   ├── VMBootTimeout
│   └── VMSnapshotError
├── SecurityError                    ← SafetyGuard 차단 시 raise
└── AbortedByUser                    ← cancel_execution 후 step 루프에서 검사
```

> server.py의 예외 → HTTP 상태 매핑: `DockerError` → 503, `SimulatorException` → 500, `RequestValidationError` → 422.

### 9.2 핵심 파일 맵

```
execution-service/
├── src/
│   ├── api/server.py              ← FastAPI 엔트리, 12개 엔드포인트 (504줄)
│   ├── orchestrator/
│   │   └── execution_orchestrator.py  ← 실행 흐름 관리, Docker/VM 라우팅 (777줄)
│   ├── docker_executor/
│   │   └── docker_executor.py     ← Docker SDK 명령 실행 (242줄)
│   ├── vm_executor/
│   │   ├── vm_executor.py         ← QEMU/KVM 제어 + SSH (514줄)
│   │   └── vm_pool.py             ← qcow2 overlay 관리 (~190줄)
│   └── common/
│       ├── safety_guard.py        ← 위험 명령 차단 (1,185줄)
│       ├── template_resolver.py   ← {{VAR}} 치환
│       └── config.py              ← 환경 변수, 기본값
├── tests/unit/                    ← 806 unit tests
├── tests/integration/             ← 16 integration tests
├── docker/                        ← attacker/victim 컨테이너
├── data/playbooks/                ← 8개 Playbook YAML
└── data/logs/                     ← 실행 결과 JSON 저장소

shared/
├── models.py                      ← Pydantic 모델 (Playbook, TestStep, StepResult, ExecutionResult)
├── exceptions.py                  ← 예외 계층
└── utils.py

progress/
├── execution-service-roadmap.md   ← 이 문서 (단일 진실 소스)
└── team-lead-memory.md            ← 팀장 운영 메모
```

### 9.3 지금 해야 할 일 (우선순위 순)

| 순위 | 작업 | Phase | 예상 소요 | 사전 조건 |
|------|------|-------|----------|----------|
| **1** | 미커밋 변경사항 커밋 (15파일 +738줄) | — | 1시간 | 없음 |
| **2** | VM 전용 Playbook(T1014) 작성 + 실환경 실행 증적 수집 | Phase 2 | 반나절 | `make vm-evidence` 통과 |
| **3** | Phase 2 DoD 체크리스트 최종 완료(Playbook 항목 포함) | Phase 2 | 증적 기반 | #2 완료 |
| ~~**4**~~ | ~~Dashboard API 2개 추가~~ | ~~Phase 4~~ | — | **이미 구현됨** (server.py:323-403). `GET /api/playbooks` + `POST /api/playbooks/{filename}/execute` |
| **4** | Dashboard UI 골격 착수 (실행 목록/상세/SSE) | Phase 4 | 2주 | Section 4 코드 예시 참조 |

### 9.4 Execution Service API 계약 요약

| 엔드포인트 | 용도 | Dashboard 사용 |
|-----------|------|---------------|
| `GET /health` | 서비스 상태 | 헬스 표시기 |
| `POST /api/execute` | Playbook 실행 | (Core Service가 호출) |
| `GET /api/executions?status=&offset=&limit=` | 이력 목록 | 메인 테이블 |
| `GET /api/status/{exec_id}` | 단건 상세 | 상세 페이지 |
| `DELETE /api/executions/{exec_id}` | 실행 취소 | 취소 버튼 |
| `GET /api/environments` | 환경 목록 | 환경 관리 |
| `POST /api/environments/setup` | 환경 시작 (레퍼런스 +1) | 시작 버튼 |
| `DELETE /api/environments/{env_id}` | 환경 정리 (활성 실행 시 409) | 정리 버튼 |
| `GET /api/logs/{exec_id}` | 전체 로그 | 로그 페이지 |
| `GET /api/logs/{exec_id}/stream` | SSE 스트리밍 | 실시간 업데이트 |
| `GET /api/playbooks` | Playbook 파일 목록 (Phase 4 추가) | Playbook 선택 |
| `POST /api/playbooks/{filename}/execute` | 파일 기반 Playbook 실행 (Phase 4 추가) | 실행 버튼 |

**`GET /api/logs/{exec_id}` 응답 형식:**
```json
{
  "exec_id": "a1b2c3d4",
  "scenario": "Quick Recon",
  "status": "success",
  "steps": [
    {"technique": "T1059.001", "command": "whoami", "status": "success",
     "output": "root", "error": "", "duration_seconds": 0.34}
  ]
}
```
> `GET /api/status/{exec_id}`와 다른 점: logs는 `started_at`, `finished_at`, `total_duration_seconds` 필드가 없고 steps만 반환.
> Dashboard의 `api_client.get_logs()`가 이 형식을 사용한다.

**`GET /api/status/{id}` vs `GET /api/logs/{id}` 차이:**

| 항목 | `GET /api/status` | `GET /api/logs` |
|------|------------------|----------------|
| response_model | ExecutionResult (Pydantic) | dict (수동 직렬화) |
| 포함 필드 | exec_id, scenario, status, started_at, finished_at, steps, total_duration_seconds | exec_id, scenario, status, steps |
| 미포함 | — | started_at, finished_at, total_duration_seconds |
| Dashboard 사용처 | 상세 페이지 (`execution_detail.html`) | 히트맵 (step별 technique 추출) |
| 파일 폴백 | ✅ (evict된 항목도 조회) | ✅ |

**`GET /api/environments` 응답:**
```json
{
  "environments": [
    {"id": "docker-default", "type": "docker", "status": "running",
     "containers": ["sim-attacker", "sim-victim"], "network": "attack-net"}
  ]
}
```
> 현재 `docker-default` 환경만 존재. VM 환경은 Orchestrator가 내부 관리 (API 미노출).
> `POST /api/environments/setup` → `{"status": "started", ...}`. 내부적으로 `_active_executions += 1`.
> `DELETE /api/environments/docker-default` → 활성 실행이 있으면 409, 없으면 docker-compose down -v.

**`GET /api/executions` 정렬 및 제한:**
- 결과는 `started_at` 내림차순 (최신 우선)
- 메모리 데이터만 반환 (evict된 항목 미포함)
- `run_in_executor` 미사용: list copy는 O(N) 경량 작업이므로 이벤트 루프에서 직접 처리

**`DELETE /api/executions/{id}` 취소 동작:**
- RUNNING → `_cancelled` set에 추가 → 다음 step 진행 전 확인 → CANCELLED 상태 전환
  - 200: `{"exec_id": "...", "status": "cancelling", "message": "취소 요청이 전달되었습니다."}`
- 이미 완료(SUCCESS/FAILED/...) → 409 Conflict
  - `{"detail": "이미 완료된 실행은 취소할 수 없습니다."}`
- 존재하지 않는 ID → 404
  - `{"detail": "실행 ID를 찾을 수 없음: ..."}`

**SSE 이벤트:** `step`(JSON), `status`(문자열), `done`(문자열), `timeout`(문자열), `error`(문자열)

### 9.5 개발 워크플로

**코드 변경 → 검증 → 커밋 사이클:**
```bash
# 1. 코드 수정

# 2. 포매팅 + 린트
make format              # 자동 수정
make lint                # 린트 검사

# 3. 테스트
cd execution-service
python -m pytest tests/unit/ -q          # 유닛 (5초)
python -m pytest tests/unit/test_XYZ.py -q  # 변경 모듈만

# 4. 통합 테스트 (Docker 변경 시)
sudo service docker start
make docker-build && make docker-up
python -m pytest tests/integration/ -q   # 30초

# 5. API 매뉴얼 테스트 (선택)
make run-exec            # uvicorn 시작
curl http://localhost:5001/health

# 6. 커밋
git add -p               # 변경사항 리뷰 후 staging
git commit -m "feat: 설명"
```

**브랜치 전략:**
- `main`: 안정 브랜치, 직접 push 금지
- `develop`: 개발 브랜치, 기능 완성 후 PR → main
- `feature/*`: 기능 브랜치 (선택, 팀 규모 감안 시 develop 직접 사용 가능)

### 9.6 Makefile 타깃 요약

```bash
make help              # 전체 명령어 목록
make setup-exec        # Execution Service 의존성 설치 (1회)
make docker-build      # attacker/victim Docker 이미지 빌드
make docker-up         # Docker 환경 시작
make docker-down       # Docker 환경 중지
make docker-test       # Docker 환경 검증 (네트워크, 서비스, 포트)
make test-exec         # Execution Service 전체 테스트
make test-unit         # 유닛 테스트만
make test-cov          # 커버리지 포함 테스트
make lint              # 코드 린트 (ruff)
make format            # 코드 포매팅 (ruff, 자동 수정)
make run-exec          # Execution Service 시작 (uvicorn :5001 --reload)
make openapi-exec      # OpenAPI JSON 내보내기
make vm-readiness      # VM 환경 준비도 점검 (/dev/kvm, QEMU, kvm 그룹)
make check             # CI 파이프라인 (format + lint + unit test)

# Dashboard (Phase 4에서 추가해야 할 타깃)
make setup-dash        # Dashboard 의존성 설치 (pip install -r dashboard/requirements.txt)
make run-dash          # Dashboard 시작 (flask run --port 8080)
make test-dash         # Dashboard 테스트 (pytest dashboard/tests/)
```

**Phase 4에서 Makefile에 추가할 타깃 (구현 템플릿):**
```makefile
.PHONY: setup-dash
setup-dash: ## Dashboard 의존성 설치
	$(PIP) install -r requirements-dev.txt
	$(PIP) install -r dashboard/requirements.txt

.PHONY: run-dash
run-dash: ## Dashboard 실행 (포트 8080)
	cd dashboard && flask run --host 0.0.0.0 --port 8080 --debug

.PHONY: test-dash
test-dash: ## Dashboard 테스트만
	$(PYTHON) -m pytest dashboard/tests/ -v
```

### 9.7 API 요청/응답 예시 (curl)

**Playbook 실행:**
```bash
curl -X POST http://localhost:5001/api/execute \
  -H 'Content-Type: application/json' \
  -d '{
    "playbook": {
      "scenario": "Quick Recon",
      "tests": [
        {"technique": "T1059.001", "command": "whoami", "target": "victim",
         "expected_output": "root"},
        {"technique": "T1082", "command": "uname -a", "target": "victim",
         "expected_output": "Linux"}
      ],
      "variables": {"CUSTOM_VAR": "custom_value"}
    },
    "options": {"timeout": 60, "cleanup": true},
    "variables": {"VICTIM_IP": "10.10.0.99"}
  }'
```

**응답 (200 OK):**
```json
{
  "exec_id": "a1b2c3d4",
  "scenario": "Quick Recon",
  "status": "success",
  "started_at": "2026-03-15T10:30:00.000000+00:00",
  "finished_at": "2026-03-15T10:30:02.500000+00:00",
  "steps": [
    {
      "technique": "T1059.001",
      "command": "whoami",
      "execution_mode": "docker",
      "status": "success",
      "output": "root",
      "error": "",
      "duration_seconds": 0.34
    },
    {
      "technique": "T1082",
      "command": "uname -a",
      "execution_mode": "docker",
      "status": "success",
      "output": "Linux victim 5.15.0 #1 SMP x86_64 GNU/Linux",
      "error": "",
      "duration_seconds": 0.28
    }
  ],
  "total_duration_seconds": 2.50
}
```

**실행 이력 조회:**
```bash
curl "http://localhost:5001/api/executions?status=failed&offset=0&limit=10"
```
```json
{
  "items": [
    {"exec_id": "x1y2z3w4", "scenario": "...", "status": "failed",
     "started_at": "...", "finished_at": "...",
     "total_duration_seconds": 5.2, "step_count": 12}
  ],
  "total": 1, "offset": 0, "limit": 10, "has_more": false
}
```

**Safety Guard 차단 시 응답 (step 레벨):**
```json
{
  "technique": "T1485",
  "command": "rm -rf /",
  "execution_mode": "docker",
  "status": "blocked",
  "output": "",
  "error": "rm -rf / (재귀 삭제로 루트/시스템 경로 대상)",
  "duration_seconds": 0.0
}
```

**422 유효성 에러 응답:**
```json
{
  "detail": "요청 유효성 검사 실패",
  "errors": [
    {"field": "playbook.scenario", "message": "Field required", "type": "missing"},
    {"field": "options.timeout", "message": "Input should be less than or equal to 3600", "type": "less_than_equal"}
  ]
}
```

### 9.8 기존 Playbook 목록 및 용도

`execution-service/data/playbooks/` 디렉토리:

| 파일 | 용도 | Step 수 | 비고 |
|------|------|---------|------|
| `linux_server_attack_playbook_v3.1.yaml` | **주력 데모** (웹 서버 침투) | 13 | 멱등성 개선, expected_output 강화. Phase 1 Playbook 가이드 반영. |
| `linux_server_attack_playbook_v3.yaml` | v3.1 이전 버전 | 12 | v3.1로 대체됨. 멱등성 문제 있음 (Step 7). |
| `linux_server_attack_playbook_v2.yaml` | v3 이전 버전 | 12 | 레거시. 템플릿 변수 미사용. |
| `linux_server_attack_playbook.yaml` | 최초 버전 | 12 | 레거시. |
| `ransomware.yaml` | 랜섬웨어 시뮬레이션 | **3** (현재) → **10** (Phase 5) | 현재 최소 skeleton. Section 5-2에 10-step 확장 드래프트 YAML 있음. Phase 5 전에 교체. |
| `privilege_escalation.yaml` | 권한 상승 시나리오 | 3 | sudo find/vim NOPASSWD 활용. |
| `recon.yaml` | 정찰 시나리오 | 3 | nmap, ip, cat /etc/passwd 등. |
| `vm_kernel_rootkit_t1014.yaml` | **VM 전용 데모** (커널 루트킷) | 3 | T1014 insmod 시뮬레이션. Phase 2 산출물. Section 2 하단 4-step YAML로 확장 가능. |

**새 Playbook 작성 시 참조:** `docs/playbook-variable-guide.md` — 변수 사용법, expected_output 패턴, 멱등성 가이드.

### 9.9 템플릿 변수 시스템

**파일:** `src/common/template_resolver.py` (82줄), `src/common/config.py` (33줄)

**동작:** Playbook 명령어의 `{{VARIABLE_NAME}}` 패턴을 실제 값으로 치환한다.

**변수 우선순위 (높은 쪽이 승):**
```
요청 레벨 변수 (request.variables)    ← 최우선
        ↓ 덮어씀
Playbook 변수 (playbook.variables)
        ↓ 덮어씀
기본 환경 변수 (config.DEFAULT_VARIABLES)  ← 최하위
```

**기본 변수 (config.DEFAULT_VARIABLES) — 15개:**
```python
ATTACKER_IP = "10.10.0.2"      VICTIM_IP = "10.10.0.3"
ATTACKER_HOST = "attacker"     VICTIM_HOST = "victim"
SUBNET = "10.10.0.0/24"       GATEWAY = "10.10.0.1"
INTERNAL_NET = "attack-net"    # Docker 네트워크 이름
SSH_PORT = "22"                HTTP_PORT = "80"
FTP_PORT = "21"                ATTACKER_HTTP_PORT = "8080"
VICTIM_USER = "victim"         VICTIM_PASSWORD = "password123"
ROOT_PASSWORD = "toor"         LOOT_DIR = "/tmp/loot"
```

**패턴:** `{{[A-Z][A-Z0-9_]*}}` — 대문자 시작, 대문자/숫자/언더스코어만 허용.

**미해결 변수 처리:** Playbook에 `{{UNKNOWN_VAR}}`가 있고 어떤 레벨에서도 정의되지 않았으면, `_resolve_playbook_commands()`에서 `ValueError` 발생 → 전체 실행 FAILED. 이는 의도적: 미정의 변수가 쉘 명령어에 그대로 전달되면 보안 위험.

**3단계 변수 결합 예시 (완전):**
```yaml
# Playbook YAML (data/playbooks/custom.yaml)
scenario: "Custom Attack"
variables:
  CUSTOM_PORT: "8443"                # Playbook 레벨
tests:
  - technique: "T1059.001"
    command: "curl http://{{VICTIM_IP}}:{{CUSTOM_PORT}}/secret"
    # {{VICTIM_IP}}는 config.DEFAULT_VARIABLES에서 → "10.10.0.3"
    # {{CUSTOM_PORT}}는 playbook.variables에서 → "8443"
```
```json
// POST /api/playbooks/custom.yaml/execute 요청 body (선택)
{
  "variables": { "CUSTOM_PORT": "9090" }  // 요청 레벨 → Playbook "8443"을 덮어씀
}
// 최종 명령: "curl http://10.10.0.3:9090/secret"
```

### 9.10 Docker/VM 자동 선택 로직

**파일:** `src/orchestrator/selector.py` (65줄)

**선택 우선순위 (코드 순서대로):**
1. `execution_mode` 명시 (docker/vm) → 그대로 사용 (AUTO이면 자동 선택으로 fall-through)
2. Technique ID 기반 → VM 필수 목록에 있으면 VM
3. 명령어 키워드 기반 → VM 키워드 포함이면 VM
4. 기본값 → Docker

**VM 필수 Technique (5개):**
- T1068 (커널 익스플로잇), T1542 (Pre-OS Boot), T1014 (Rootkit)
- T1599 (Network Boundary Bridging), T1601 (Modify System Image)
- 서브기법도 매칭: `T1014.001` → 베이스 `T1014` 비교

**VM 키워드 (11개, 대소문자 무시, 단어 경계 매칭):**
`kernel`, `rootkit`, `bootkit`, `driver`, `hypervisor`, `firmware`, `bios`, `uefi`, `insmod`, `modprobe`, `kexec`

**WHY Docker가 기본값인가:** 부팅 시간(즉시 vs 10-15초), 리소스(경량 vs 512MB RAM), 격리 해제 속도(즉시 vs overlay 삭제). VM은 커널 레벨 공격(insmod 등)에만 필요하므로, 대부분의 ATT&CK 기법은 Docker에서 충분.

### 9.11 주요 모델 (shared/models.py)

```python
# ── Enum ──
class ExecutionMode(str, Enum):  # auto, docker, vm
class ExecutionStatus(str, Enum):  # pending, queued, running, success, completed, failed, blocked, timeout, cancelled

# ── 요청 ──
class TestStep(BaseModel):
    technique: str               # "T1059.001" (max_length=20)
    executor: str = "bash"
    command: str                 # 실행 명령 (max_length=10000)
    target: Literal["victim", "attacker"] = "victim"
    execution_mode: Optional[ExecutionMode] = None  # 미지정=자동선택
    expected_output: Optional[str] = None  # 정규식 패턴 (re.search 사용)

class Playbook(BaseModel):
    scenario: str                # max 200자
    tests: list[TestStep]        # 1~100개
    variables: dict[str, str] = {}
    # model_validator: scenario_name → scenario, steps → tests 자동 매핑

class ExecutionOptions(BaseModel):
    timeout: int = 300           # 1~3600초
    cleanup: bool = True

class ExecuteRequest(BaseModel):
    playbook: Playbook
    options: ExecutionOptions = ExecutionOptions()
    variables: dict[str, str] = {}  # 요청 레벨 (playbook 변수보다 우선)
    # model_validator: legacy timeout/cleanup/execution_mode 자동 매핑

# ── 응답 ──
class StepResult(BaseModel):
    technique: str
    command: str
    execution_mode: ExecutionMode
    status: ExecutionStatus
    output: str = ""
    error: str = ""
    duration_seconds: float = 0.0

class ExecutionResult(BaseModel):
    exec_id: str
    scenario: str
    status: ExecutionStatus
    started_at: datetime
    finished_at: Optional[datetime] = None
    steps: list[StepResult] = []
    total_duration_seconds: float = 0.0
```

**Core 호환 자동 매핑 (Pydantic model_validator):**
- `scenario_name` → `scenario` (Playbook)
- `steps` → `tests` (Playbook)
- 루트 `timeout`/`cleanup` → `options.timeout`/`options.cleanup` (ExecuteRequest)
- 루트 `execution_mode`: `"docker"`/`"docker_only"` → DOCKER, `"vm"`/`"vm_only"` → VM → 각 step의 `execution_mode`에 적용 (단, 이미 명시적 mode가 있는 step은 건너뜀) (ExecuteRequest)

이 매핑 덕분에 Core Service가 legacy 형식으로 보내도 Execution Service가 정상 수신한다.

**입력 유효성 검증 제한 (Pydantic Field 제약):**

| 필드 | 제약 | 초과 시 |
|------|------|--------|
| `technique` | max_length=20 | 422 에러 |
| `command` | max_length=10000 | 422 에러 |
| `scenario` | max_length=200 | 422 에러 |
| `tests` (Playbook) | min=1, max=100개 | 422 에러 |
| `timeout` | ge=1, le=3600 | 422 에러 |
| `target` | Literal["victim", "attacker"] | 422 에러 |
| `limit` (list_executions) | ge=1, le=200 | 422 에러 |
| `exec_id` (URL 경로) | `^[a-f0-9\-]{1,64}$` (server.py) | 400 에러 |

> WHY `command` max_length=10000: 일반적인 공격 명령은 100자 미만이지만, 다단계 명령(파이프 체인, 인라인 스크립트)이 길어질 수 있다. 10KB는 합리적 상한.
> WHY `tests` max=100: Playbook당 100 step을 초과하는 시나리오는 실행 시간(각 30초+ × 100 = 50분)이 비현실적.

**shared/models.py 구조 (2중 모델):**
```
shared/models.py (238줄)
├── 공통 Enum
│   ├── ExecutionMode: auto, docker, vm
│   └── ExecutionStatus: 9종 (pending, queued, running, success, completed, failed, blocked, timeout, cancelled)
│
├── Core Service용 (dataclass) — 김가경/김민석 사용
│   ├── TTP: technique_id, name, tactics, platforms, description
│   ├── AttackStep: description, technique, parameters, stage, ttp_id
│   └── Scenario: scenario_name, description, steps (List[AttackStep])
│
├── Execution Service용 (Pydantic BaseModel) — 최동진 사용
│   ├── TestStep: technique, executor, command, target, execution_mode, expected_output
│   ├── Playbook: scenario, tests, variables + _normalize_legacy_fields validator
│   ├── ExecutionOptions: timeout, cleanup
│   ├── ExecuteRequest: playbook, options, variables + _normalize_legacy_request_fields validator
│   ├── StepResult: technique, command, execution_mode, status, output, error, duration_seconds
│   └── ExecutionResult: exec_id, scenario, status, started_at, finished_at, steps, total_duration_seconds
│
└── 레거시 호환 (Core Service가 사용, Execution에서는 미사용)
    ├── AtomicTest: technique, name, executor, command, target, execution_mode, cleanup, timeout
    └── TestResult: technique, status, output, error, exit_code, duration_seconds
```
> 두 모델 체계가 공존하는 이유: Core Service는 Python dataclass를 사용하고, Execution Service는 FastAPI 호환을 위해 Pydantic을 사용한다. Pydantic validator가 Core의 dataclass 형식을 자동 변환한다.

**Playbook YAML 스키마 레퍼런스 (파일 기반 실행용):**

`data/playbooks/` 디렉토리에 저장되는 YAML 파일의 완전한 스키마. `POST /api/playbooks/{filename}/execute`로 실행된다.

```yaml
# ── 필수 필드 ──
scenario: "Ransomware Simulation"     # string, max 200자
tests:                                 # 1~100개 (필수)
  - technique: "T1059.001"            # string, max 20자 (필수)
    command: "whoami"                  # string, max 10000자 (필수)
    # ── 선택 필드 (기본값 표시) ──
    executor: "bash"                   # string, 기본값 "bash"
    target: "victim"                   # "victim" | "attacker", 기본값 "victim"
    execution_mode: null               # "docker" | "vm" | null(=자동선택), 기본값 null
    expected_output: "^root$"          # 정규식 패턴 (re.search), null이면 검증 생략

# ── 선택 필드 ──
variables:                             # Playbook 레벨 변수 (기본값보다 우선)
  CUSTOM_VAR: "custom_value"
```

**핵심 주의사항:**
- `expected_output`은 **정규식**이다 (리터럴 문자열이 아님). `re.search(pattern, stdout)`로 평가.
- `execution_mode: null` → Orchestrator가 technique ID + command 키워드로 Docker/VM 자동 선택 (9.10 참조)
- YAML 파일 이름 제약: `^[A-Za-z0-9._-]{1,200}\.ya?ml\Z` (경로 순회 방어용 정규식)
- 템플릿 변수 `{{VICTIM_IP}}` 등을 command에 사용 가능 (9.9 참조)

**최소 실행 가능 Playbook 예시:**
```yaml
scenario: "Simple Test"
tests:
  - technique: "T1059.001"
    command: "whoami"
```

**ExecutionStatus 상태 전이:**
```
          POST /api/execute
               │
               ▼
           ┌─────────┐
           │ RUNNING  │─────────────────────────────────────┐
           └────┬─────┘                                     │
                │ _execute_inner() 시작                     │ DELETE /api/executions/{id}
                │                                           │ → _cancelled.add(exec_id)
      ┌─────────┼──────────┐                               │
      ▼         ▼          ▼                               ▼
  각 step   timeout    에러 발생              ┌────────────┐
  순회      (300s)     (Docker/VM)            │ CANCELLED  │
      │         │          │                  └────────────┘
      ▼         ▼          ▼
  ┌─────────────────────────────┐
  │   _determine_final_status() │
  │                             │
  │ _cancelled set → CANCELLED  │
  │ all SUCCESS    → SUCCESS    │
  │ any non-SUCCESS→ FAILED     │
  └──────────┬──────────────────┘
             │
      ┌──────┼──────┐
      ▼      ▼      ▼
  SUCCESS  FAILED  CANCELLED
```

> **PENDING/QUEUED 미사용:** 현재 구현에서는 요청 즉시 RUNNING으로 전환된다. 큐 시스템이 없으므로 PENDING/QUEUED는 Enum에만 정의되어 있고 실제로 설정되지 않는다.

### 9.12 구체적 실행 워크스루 (v3.1 Playbook 일부)

개발자가 전체 흐름을 이해할 수 있도록, v3.1 Playbook의 Step 1 (T1059.001, whoami)이 실행되는 과정을 추적한다.

```
1. 클라이언트 → POST /api/execute (Playbook JSON)
   server.py:159 — FastAPI가 JSON → ExecuteRequest 변환 (Pydantic 유효성 검사)

2. server.py:168 — run_in_executor로 스레드 풀에 위임
   orchestrator.execute(request) 호출

3. orchestrator:244 — exec_id = "a1b2c3d4" 생성
   orchestrator:248-256 — RUNNING 상태 저장 (SSE 조회 가능)

4. orchestrator:451-453 — 템플릿 변수 치환
   "sshpass -p {{VICTIM_PASSWORD}} ssh {{VICTIM_USER}}@{{VICTIM_IP}} whoami"
   → "sshpass -p password123 ssh victim@10.10.0.3 whoami"
   (실제 v3.1에서는 docker exec이므로 치환 불필요한 step도 있음)

5. orchestrator:454, 514-519 — 각 step의 execution_mode 결정
   Step 1: T1059.001, command="whoami" → Docker (기본값, VM 필수 아님)
   → needs_docker = True

6. orchestrator:457-487 — Docker 환경 시작
   _acquire_docker_env() → docker_executor.is_environment_running()
   → False이면: docker-compose up -d (attacker/victim 컨테이너 시작)
   → _active_executions: 0 → 1

7. orchestrator:514 — Step 순회 시작
   orchestrator:558 — SafetyGuard.check("whoami", "docker")
   → ALLOW (위험하지 않은 명령)

8. orchestrator:609-611 — docker_executor.execute_step(step, timeout=30)
   docker_executor:126 — client.containers.get("sim-victim")
   docker_executor:127 — _exec_with_timeout(container, "whoami", 30)

9. docker_executor:209-213 — 데몬 스레드에서:
   container.exec_run(["timeout", "30", "bash", "-c", "whoami"], demux=True)
   → exit_code=0, stdout=b"root\n", stderr=b""

10. docker_executor:153-158 — exit_code == 0 → SUCCESS
    → StepResult(technique="T1059.001", command="whoami",
       execution_mode=DOCKER, status=SUCCESS, output="root")

11. orchestrator:637-666 — expected_output 검증
    re.search("root", "root") → 매칭 OK → 상태 유지 (SUCCESS)

12. orchestrator:668-670 — steps.append(step_result)
    _update_running_steps() → SSE가 이 step을 전송 가능

13. (나머지 11개 step도 동일 과정 반복)

14. orchestrator:673-678 — finally: _release_docker_env(cleanup=True)
    _active_executions: 1 → 0, 마지막 사용자 → docker-compose down -v

15. orchestrator:681-704 — 최종 결과 저장
    all_success=True → status=SUCCESS
    _executions[exec_id] = ExecutionResult
    _persist_result() → data/logs/a1b2c3d4.json

16. server.py → JSON 응답 반환
```

### 9.13 트러블슈팅 가이드

| 증상 | 원인 | 해결 |
|------|------|------|
| `DockerError: Docker 데몬에 연결할 수 없음` | Docker 데몬 미실행 (WSL2) | `sudo service docker start` |
| `docker-compose up 실패` | 이미지 미빌드 또는 포트 충돌 | `make docker-build`, `docker ps`로 충돌 확인 |
| `컨테이너를 찾을 수 없음: sim-victim` | 컨테이너 이름 불일치 또는 미실행 | `docker ps -a` 확인, `make docker-up` |
| `503 실행 환경 사전 점검 실패` + `DOCKER_NOT_READY` | Docker daemon down / docker-compose 미설치 | Docker daemon 기동 + `docker-compose --version` 확인 |
| `503 실행 환경 사전 점검 실패` + `VM_NOT_READY` | `/dev/kvm`/QEMU/Golden Image/KVM 가속 미충족 | `make vm-readiness` 실행 후 메시지 순서대로 조치 |
| `VMError: QEMU 즉시 종료` | /dev/kvm 권한 없음 또는 QEMU 미설치 | `make vm-readiness` → 안내 메시지 확인 |
| `VMBootTimeout: VM SSH 연결 대기 시간 초과` | Golden Image 손상 또는 cloud-init 미완료 | 콘솔 모드로 부팅하여 확인 (`-nographic` 출력 관찰) |
| `ValueError: 미해결 템플릿 변수` | Playbook에 `{{VAR}}`가 정의 안 됨 | config.py DEFAULT_VARIABLES 또는 Playbook variables에 추가 |
| 테스트 실패: `ModuleNotFoundError` | PYTHONPATH 미설정 | `cd execution-service && python -m pytest tests/unit/` (모듈 경로 자동 설정) |
| SSE가 즉시 `done`을 보냄 | 실행이 이미 완료됨 | 실행 중에 SSE 연결해야 함. `status=running` 확인 후 연결. |
| SSE 로그에 `timeout: 스트리밍 타임아웃` | 실행은 계속될 수 있으나 스트림 TTL(10분) 도달 | 상세 페이지 재접속(새 EventSource 연결) 또는 TTL 상향 조정 |
| `422 요청 유효성 검사 실패` | JSON 형식 불일치 | 에러 응답의 `errors[].field`로 어떤 필드가 문제인지 확인 |
| 통합 테스트 느림/불안정 | Docker 환경 cold start | `make docker-up` 후 테스트 실행 (환경 사전 준비) |
| Dashboard "연결 거부" 또는 빈 페이지 | Execution Service(5001) 미실행 | Execution Service를 먼저 시작. `EXECUTION_API_BASE` 환경변수 확인 (기본: `http://localhost:5001`) |

**로그 읽기:**
```bash
# structlog는 JSON 형식으로 출력
# 키: event(이벤트명), exec_id, technique, status, duration, error 등
uvicorn src.api.server:app --port 5001 2>&1 | python -m json.tool

# 특정 실행 추적
uvicorn ... 2>&1 | grep "a1b2c3d4"
```
