# Execution Service 로드맵 — C(최동진) 남은 작업 계획

> 작성일: 2026-02-23
> 반복 검증: Ralph-loop iteration 5 (최종 — QEMU 명령어 + 의존성 다이어그램)
> 상태: 계획 확정

**Phase 의존성:**
```
Phase A (Week 4) ─── 독립 (즉시 시작 가능)
  ├─ A-1: 결과 영속화 ──────────────┐
  ├─ A-3: Playbook v3.1             │
  └─ A-4: git commit                │
                                    ▼
Phase B (Week 5-7) ── 독립      Phase D (Week 10-12)
  └─ VM Executor ──────────────► D-3: VM 결과 표시
                                D-1~5: Dashboard
                                    ▲
Phase C (Week 8-9) ── Core 의존  │
  └─ Core 통합 ─────────────────┘
                                    │
Phase E (Week 13-16) ◄─────────────┘
  └─ E2E + 데모 + 보고서
```
- A-1 (결과 저장) → D (Dashboard가 데이터 조회)
- B (VM Executor) → D (VM 결과 표시), E (데모 시나리오 2)
- C (Core 통합) → D (Playbook 목록), E (E2E 파이프라인)
- A, B는 **독립적으로 병행 가능** (실제로는 A를 먼저 완료)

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

### 완성된 것

| 모듈 | 규모 | 테스트 |
|------|------|--------|
| Docker Executor | ~215줄 | 14 통합테스트 |
| Safety Guard | ~680줄 | 270+ 우회 테스트 |
| Orchestrator | ~560줄 | 100+ 스레딩 + 22 템플릿 테스트 |
| API Server (FastAPI) | ~270줄, 9 엔드포인트 | 통합테스트 포함 |
| 템플릿 변수 시스템 | template_resolver + config | 30 테스트 |
| 출력 검증 (expected_output) | orchestrator 내장 | 12 테스트 |
| Docker 환경 | attacker/victim + CGI + C2 | 빌드/검증 완료 |
| Playbook 가이드 | Core Service 팀 전달용 | 작성 완료 |
| **합계** | | **712 unit + 14 integration** |

### 미완성

| 항목 | 실현 가능성 | 비고 |
|------|------------|------|
| VM Executor | **높음** | /dev/kvm 사용 가능, QEMU/KVM 경로 확인됨 |
| 실행 결과 영속 저장 | 높음 | JSON 파일 저장, 간단한 작업 |
| Dashboard | 높음 | Flask + Bootstrap, 계획서 기준 |
| Core Service 통합 | **Core API 의존** | 현재 미존재, Mock으로 선작업 |

### 리소스 버짓 (2026-02-23 실측)

| 항목 | 수치 | 비고 |
|------|------|------|
| RAM 총량 | 7.6 GiB | WSL2 기본 할당 |
| RAM 가용 | 6.3 GiB | Docker 미실행 시 |
| CPU | 16 vCPU (vmx) | KVM 가속 가능 |
| 디스크 가용 | 942 GB | 충분 |
| /dev/kvm | **존재** | crw-rw---- root:kvm |
| kvm 그룹 멤버십 | **미등록** | `sudo usermod -aG kvm $USER` 필요 |
| QEMU | **미설치** | Week 5 설치 예정 |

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

## 1. Phase A: 품질 마무리 + 결과 영속화 (Week 4)

**기간:** 2/23 ~ 3/1
**목표:** 잔여 이슈 정리, Dashboard용 데이터 저장소 구축

| ID | 작업 | 구체적 내용 | 산출물 | 예상 시간 |
|----|------|------------|--------|----------|
| A-1 | 실행 결과 JSON 저장 | `_execute_inner()` 완료 시 `result.model_dump_json()`을 `data/logs/{exec_id}.json`에 저장. `GET /api/logs/{exec_id}`에서 파일 기반 조회 추가. | 코드 + 테스트 | 3시간 |
| ~~A-2~~ | ~~통합 테스트 수정~~ | ~~`test_sleep_timeout` 실패~~ → **해결됨** (2026-02-24 재확인: 14/14 통과). 타이밍 의존 일시적 실패였음. | ~~테스트 그린~~ | ~~1시간~~ |
| A-3 | Playbook v3.1 | 비판적 검증 5가지 반영 (아래 상세) | YAML 파일 | 2시간 |
| A-4 | git commit + progress 기록 | 미커밋 변경사항 정리 (아래 상세) | 커밋 + 문서 | 1시간 |

**A-4 미커밋 변경사항 (2026-02-24 확인):**

수정된 파일 (6개):
- `execution-service/docker/attacker/Dockerfile`, `entrypoint.sh` — C2 수신 서버
- `execution-service/docker/victim/Dockerfile`, `entrypoint.sh` — CGI 취약 웹앱
- `execution-service/src/orchestrator/execution_orchestrator.py` — expected_output 검증, 템플릿 resolved
- `shared/models.py` — TestStep.expected_output, Playbook.variables 추가

새 파일 (10개):
- `docs/playbook-variable-guide.md` — Core Service 팀 전달용 가이드
- `execution-service/docker/victim/cgi-bin/cmd.sh`, `upload.sh` — CGI 스크립트
- `execution-service/src/common/config.py`, `template_resolver.py` — 템플릿 시스템
- `execution-service/tests/unit/test_orchestrator_template.py`, `test_template_resolver.py` — 테스트
- `execution-service/data/playbooks/*.yaml` — Playbook v1/v2/v3
- `progress/execution-service-roadmap.md` — 이 문서

제외할 파일 (정리 필요):
- `linux_attack_lookup.json`, `test_3_23_playbook.yaml` — 임시 파일, 삭제

**A-3 Playbook v3.1 구체적 변경 사항:**

| 문제 | v3 현재 | v3.1 수정 |
|------|---------|-----------|
| Step 7 멱등성 위장 | `pkill rsyslogd && echo 'RSYSLOG_STOPPED' \|\| ... echo 'RSYSLOG_NOT_RUNNING'` — 두 번째 실행에서도 SUCCESS | `pgrep rsyslogd && pkill rsyslogd && echo 'RSYSLOG_STOPPED'` — rsyslog가 없으면 exit 1 → FAILED (정직) |
| Step 7 expected_output | `RSYSLOG_STOPPED\|RSYSLOG_NOT_RUNNING` (둘 다 매칭) | `RSYSLOG_STOPPED` (실제 kill 성공만 인정) |
| Step 2 느슨한 패턴 | `Linux` (너무 포괄적) | `Linux.*Ubuntu` (OS 종류까지 확인) |
| Step 5 느슨한 패턴 | `root` (어디서든 매칭) | `root\\s+.*\\d+:\\d+` (ps aux 형식 매칭) |
| Step 10→12 검증 순서 | Step 10에서 archive 생성, Step 12에서 즉시 삭제 | Step 10.5 추가: `unzip -l {{LOOT_DIR}}/loot.zip` (expected: `secrets.txt`), archive 내용 검증 후 삭제 |
| Step 12 불완전 흔적 | transferred_file + loot.zip만 삭제 | `userdel {{EVIL_USER}} 2>/dev/null; rm -f /tmp/transferred_file {{LOOT_DIR}}/loot.zip && ... && echo 'TRACES_REMOVED'` |
| Step 12 expected_output | `TRACES_REMOVED` | `TRACES_REMOVED` (동일, userdel은 검증 불필요) |

**A-1 구현 방식:**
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

## 2. Phase B: VM Executor (Week 5-7)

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
| 월 | 1) `sudo usermod -aG kvm $USER` (현재 미등록 확인됨) + WSL 재시작, 2) `sudo apt install qemu-system-x86 qemu-utils cloud-image-utils paramiko` | `qemu-system-x86_64 --version` + `ls -la /dev/kvm` 권한 확인 |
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

**PoC 실패 시 대응:** KVM이 WSL 업데이트로 깨지면 → TCG 모드 (느리지만 동작). 그래도 안 되면 → VM Executor 인터페이스만 구현하고 "WSL2 환경 제약" 문서화.

#### Week 6 (3/9-3/15): VMExecutor 코어 구현

**파일:** `src/vm_executor/vm_executor.py`

```
class VMExecutor:
    start_environment()        # QEMU 프로세스 시작, SSH 대기
    stop_environment()         # QEMU 프로세스 종료, overlay 삭제
    is_environment_running()   # 프로세스 존재 + SSH 응답 확인
    execute_step(step, timeout) -> StepResult  # SSH로 명령 실행
```

| 일 | 작업 |
|----|------|
| 월-화 | VMExecutor 기본 골격: start/stop/is_running (subprocess로 QEMU 관리) |
| 수-목 | execute_step 구현: paramiko SSH 연결 → 명령 실행 → StepResult 반환 |
| 금 | _exec_with_timeout 패턴 적용: SSH 실행에 호스트 측 타임아웃 |

**의존성 추가 (requirements.txt):**
- `paramiko` — 현재 미포함 (2026-02-23 확인), Week 5 초에 추가 필요
- `qemu-system-x86`, `qemu-utils`, `cloud-image-utils` — OS 패키지 (apt)

**핵심 설계:**
- DockerExecutor와 동일한 `execute_step(step, timeout) -> StepResult` 시그니처
- QEMU 프로세스는 `-daemonize` 모드로 백그라운드 실행
- SSH 포트: host 2222 → guest 22 (user networking의 hostfwd)
- 타임아웃: DockerExecutor의 `_exec_with_timeout` 데몬 스레드 패턴 그대로 재활용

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

# Overlay 기반 실행 (매 실행마다)
qemu-img create -f qcow2 -b victim-golden.qcow2 -F qcow2 overlay-{exec_id}.qcow2
qemu-system-x86_64 \
  -machine q35,accel=kvm \
  -m 512 \
  -smp 2 \
  -nographic \
  -daemonize \
  -pidfile /tmp/qemu-{exec_id}.pid \
  -drive file=overlay-{exec_id}.qcow2,format=qcow2 \
  -netdev user,id=net0,hostfwd=tcp::2222-:22 \
  -device virtio-net-pci,netdev=net0

# seed.iso 생성
cloud-localds seed.iso user-data.yaml
```

#### Week 7 (3/16-3/22): 풀 관리 + Orchestrator 연동 + 테스트

| 일 | 작업 |
|----|------|
| 월 | vm_pool.py: backing file 체인 관리 (overlay 생성/삭제) |
| 화 | Orchestrator 연동: `ExecutionMode.VM` → VMExecutor 라우팅, `WARN_VM_ONLY` → `ALLOW` 처리 |
| 수-목 | 테스트: 아래 테스트 매트릭스 참조 |
| 금 | VM 전용 Playbook 작성: 커널 모듈 로드 데모 (T1014) |

**VM Executor 테스트 매트릭스:**

Unit 테스트 (mock subprocess + mock paramiko, ~20개):

| 카테고리 | 테스트 | 검증 내용 |
|----------|--------|-----------|
| start_environment | QEMU 프로세스 시작 | subprocess.Popen 호출 인자 (qcow2 경로, -m 512, hostfwd) |
| start_environment | SSH 대기 루프 | 최대 30초 polling, 연결 성공 시 반환 |
| start_environment | SSH 대기 타임아웃 | 30초 초과 시 VMBootTimeout 발생 |
| stop_environment | QEMU 프로세스 종료 | process.terminate() + wait(5) 호출 |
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

## 3. Phase C: Core Service 통합 준비 (Week 8-9)

**기간:** 3/23 ~ 4/5
**목표:** Core Service가 생성한 Playbook을 바로 실행할 수 있도록 인터페이스를 확보한다.
**의존성:** Core Service API — 현재 collector + generator만 존재, converter 미구현 (2026-02-23 확인). Mock 기반 선작업.

| ID | 작업 | 내용 | 예상 시간 |
|----|------|------|----------|
| C-1 | Core Service Playbook 형식 분석 | `core-service/src/converter/playbook_converter.py` 출력 형식 vs `shared/models.py` Playbook 비교 | 반나절 |
| C-2 | 어댑터 레이어 (필요 시) | Core의 Playbook dataclass → Execution의 Pydantic Playbook 변환 | 1일 |
| C-3 | OpenAPI 스펙 공유 | FastAPI `/docs` 확인, Core 팀에 스키마 전달 | 2시간 |
| C-4 | 에러 응답 고도화 | 422 Validation Error에 필드별 상세 메시지 | 반나절 |
| C-5 | 실행 이력 API 보강 | `GET /api/executions` 페이지네이션 + 상태 필터 | 반나절 |

**C-1 예상 불일치:**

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

## 4. Phase D: Dashboard (Week 10-12)

**기간:** 4/6 ~ 4/26
**목표:** 웹 UI에서 Playbook 실행 및 결과 확인이 가능하도록 한다.
**기술:** Flask + Jinja2 + Bootstrap 5 + Chart.js (계획서 기준)

| ID | 작업 | 내용 | 예상 시간 |
|----|------|------|----------|
| D-1 | Flask 앱 골격 | `dashboard/app.py`, 라우팅, Execution Service API 프록시 (`requests` 라이브러리) | 2일 |
| D-2 | 실행 이력 목록 | `templates/executions.html` — 테이블, 상태 뱃지, 페이지네이션 | 2일 |
| D-3 | 실행 상세 페이지 | `templates/results.html` — step별 아코디언, 출력/에러 표시, 타임라인 | 3일 |
| D-4 | 실시간 로그 | JavaScript `EventSource` → SSE 엔드포인트 연동 | 2일 |
| D-5 | ATT&CK 히트맵 | Tactic × Technique 테이블, 셀 색상 (녹/적/회), Chart.js 도넛 차트 | 2일 |

**D-4 SSE 연동 (구체화):**
```javascript
// templates/results.html
const source = new EventSource('/api/proxy/logs/' + execId + '/stream');
source.onmessage = function(event) {
    const step = JSON.parse(event.data);
    appendStepResult(step);  // DOM에 결과 추가
};
source.onerror = function() {
    source.close();  // 실행 완료 시 자동 종료
};
```
Execution Service의 SSE 엔드포인트 (`GET /api/logs/{exec_id}/stream`)는 이미 구현되어 있으므로, Dashboard에서는 EventSource로 연결하기만 하면 된다.

**D-5 간이 히트맵 (ATT&CK Navigator 대신):**

Full ATT&CK Navigator는 Angular 앱으로 재구현 불가. 대신:
- 실행된 Technique을 Tactic 칼럼으로 그룹핑한 HTML 테이블
- 셀 색상: 녹(SUCCESS), 적(FAILED), 회(BLOCKED), 청(TIMEOUT)
- 상단에 Chart.js 도넛 차트로 전체 성공률
- 필요 시 ATT&CK Navigator JSON 형식으로 export → 공식 도구에서 열기

---

## 5. Phase E: 통합 + 데모 (Week 13-16)

**기간:** 4/27 ~ 5/24

| ID | 작업 | 내용 | 예상 시간 |
|----|------|------|----------|
| E-1 | E2E 통합 | Core Service → Execution Service → Dashboard 전체 파이프라인 검증 | 1주 |
| E-2 | 데모 시나리오 3개 | 아래 상세 | 1주 |
| E-3 | 기술 보고서 | Execution Service 설계, Safety Guard 검증 (30차 문서 기반), Docker/VM 혼합 아키텍처, 시뮬레이션 범위와 한계 | 1주 |
| E-4 | 시연 영상 + 발표 | 전체 파이프라인 데모 영상, PPT | 1주 |

**E-2 데모 시나리오:**

| # | 시나리오 | 환경 | TTP | 데모 포인트 |
|---|----------|------|-----|------------|
| 1 | 웹 서버 침투 + 데이터 유출 | Docker | T1190, T1082, T1016, T1018, T1057, T1552, T1562, T1105, T1136, T1560, T1041, T1070 (12) | CGI RCE → 자격증명 탈취 → C2 유출. 현재 v3 기반. expected_output으로 각 step 검증. |
| 2 | 커널 루트킷 시뮬레이션 | VM | T1082, T1014, T1070 (4) | insmod → lsmod → dmesg 확인. **Docker 불가 / VM 전용**을 시연하여 혼합 실행의 필요성 증명. |
| 3 | 랜섬웨어 시뮬레이션 | Docker | T1059, T1486, T1490, T1041 (8-10) | 파일 암호화 (openssl) → 랜섬노트 생성 → 백업 삭제 → C2 키 전송 |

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

### VM Executor를 QEMU/KVM으로 선택한 근거

**조사 결과 요약:**
- WSL2에서 /dev/kvm 사용 가능 (32 vCPU vmx 플래그, kvm_intel 모듈 로드됨)
- Ubuntu Cloud Image + cloud-init으로 Docker Victim과 동일한 취약 환경 구성 가능
- qcow2 backing file overlay로 스냅샷 초기화 <100ms
- KVM 가속 시 VM 부팅 10-15초 (Golden Image 기반)
- subprocess + SSH가 DockerExecutor와 동일한 패턴으로 구현 가능
- Hello World 커널 모듈로 T1014 (Rootkit) capability 시연 가능

---

## 8. 주차별 체크리스트 (자기 검증용)

### Week 4 완료 기준
- [x] `data/logs/{exec_id}.json` 자동 저장 동작 (2026-02-24, 7 테스트 + 실행 검증)
- [x] 통합 테스트 전부 그린 (14/14 확인, 2026-02-24)
- [x] 유닛 테스트 전부 그린 (719개, 2026-02-24)
- [x] Playbook v3.1 실행 시 13/13 SUCCESS (2026-02-24)
- [x] v3.1의 Step 7이 두 번째 실행에서 정직하게 FAILED 보고 (멱등성 검증 성공)
- [x] git commit 완료 (5개 논리적 커밋, 임시 파일 정리)
- [x] progress 기록 업데이트

### Week 7 완료 기준
- [ ] `sudo usermod -aG kvm $USER` 완료, `/dev/kvm` 접근 가능
- [ ] QEMU VM이 <15초에 부팅되고 SSH 접속 가능
- [ ] `insmod hello.ko` → `lsmod | grep hello` 성공
- [ ] VMExecutor.execute_step()이 StepResult 반환
- [ ] Orchestrator가 `execution_mode: vm` step을 VM에서 실행
- [ ] VM 전용 Playbook (T1014) 실행 성공
- [ ] Unit 테스트 20개 + Integration 테스트 5개 통과 (또는 @pytest.mark.skip 사유 기재)

### Week 9 완료 기준
- [ ] Core Service Playbook 형식 호환성 확인 (또는 어댑터 구현)
- [ ] OpenAPI 스펙 Core 팀에 공유
- [ ] 에러 응답에 필드별 상세 메시지

### Week 12 완료 기준
- [ ] Dashboard에서 Playbook 실행 이력 조회 가능
- [ ] 실행 상세 (step별 결과) 표시
- [ ] SSE 실시간 로그 스트리밍 동작
- [ ] ATT&CK 히트맵 표시

### Week 16 완료 기준
- [ ] E2E 파이프라인 (Core → Execution → Dashboard) 동작
- [ ] 데모 시나리오 3개 검증 완료
- [ ] 기술 보고서 제출
- [ ] 시연 영상 촬영
