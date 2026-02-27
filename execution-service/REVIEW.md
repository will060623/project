# Execution Service 코드 리뷰 — Critical Findings

> 리뷰 일시: 2026-02-25
> 대상: execution-service/src/**, shared/models.py, shared/exceptions.py, docker-compose.yml

---

## CRITICAL — 즉시 수정 필요

### 1. VM Executor 동시성 미지원 — 다중 실행 시 상태 충돌
**파일**: `vm_executor/vm_executor.py:61-63`

VMExecutor는 인스턴스 변수 `_qemu_process`, `_overlay_path`, `_exec_id`가 단일 VM만 추적한다.
Orchestrator에서 2개 이상의 Playbook이 동시에 VM step을 실행하면:

```python
# Playbook A가 VM 시작
self._exec_id = "aaaa"           # exec_id 덮어쓰기
self._qemu_process = process_A

# Playbook B가 _acquire_vm_env() 호출
# is_environment_running() == True → VM 재사용
# 하지만 _exec_id는 여전히 "aaaa"

# Playbook A가 완료 후 _release_vm_env(cleanup=True)
# → stop_environment() → process_A 종료
# Playbook B의 실행 중인 명령이 갑자기 죽음
```

**영향**: VM step이 포함된 동시 실행 시 데이터 손실, 예측 불가 동작
**수정안**: VMExecutor를 exec_id별 독립 인스턴스로 분리하거나, VM 실행을 직렬화하는 큐 도입

---

### 2. VM 네트워크 격리 부재 — 인터넷 접근 가능
**파일**: `vm_executor/vm_executor.py:244-253`

```python
cmd = [
    "qemu-system-x86_64",
    ...
    "-netdev", f"user,id=net0,hostfwd=tcp::{self._ssh_port}-:22",
    ...
]
```

QEMU user-mode networking은 NAT를 통해 **호스트의 네트워크 스택을 공유**한다.
VM 내부에서 `curl http://외부사이트.com`이 성공한다.

Docker는 `internal: true`로 외부 통신을 완전 차단하지만, VM은 이 보호가 없다.

**영향**: VM에서 실행되는 공격 명령이 실제 외부 서버에 도달할 수 있음 (CRITICAL 보안 위험)
**수정안**: QEMU에 `-netdev user,id=net0,restrict=on,hostfwd=tcp::{port}-:22` 추가 (`restrict=on`이 외부 접근 차단)

---

### 3. Safety Guard 우회 — eval + 변수 할당
**파일**: `common/safety_guard.py`

```bash
# 이 명령은 Safety Guard를 통과함:
cmd='rm -rf /'; eval $cmd
```

`_split_command`가 `;`으로 분리 → 세그먼트 1: `cmd='rm -rf /'` (변수 할당 → 건너뜀), 세그먼트 2: `eval $cmd` (`eval`은 skip_prefix → `$cmd`가 명령어 이름 → 매칭 안됨).

마찬가지로:
```bash
# base64 인코딩
echo 'cm0gLXJmIC8=' | base64 -d | bash

# here-string
bash -c "$(cat <<< 'rm -rf /')"
```

**영향**: Safety Guard가 인코딩/간접 실행을 차단하지 못함
**수정안**:
- `eval`, `bash -c`, `sh -c` 뒤에 오는 변수 참조(`$VAR`)를 의심 패턴으로 경고
- base64 파이프 → bash/sh 패턴 탐지 추가
- 단, 컨테이너 격리(seccomp, capability 제한)가 2차 방어선이므로 severity는 MEDIUM

---

## HIGH — 가급적 빠른 수정

### 4. ExecutionStatus.COMPLETED가 eviction에서 누락
**파일**: `orchestrator/execution_orchestrator.py:143-153`

```python
completed = [
    (eid, r) for eid, r in self._executions.items()
    if r.status in (
        ExecutionStatus.SUCCESS,
        ExecutionStatus.FAILED,
        ExecutionStatus.TIMEOUT,
        ExecutionStatus.CANCELLED,
    )
]
```

`ExecutionStatus.COMPLETED`가 eviction 대상에 포함되지 않음.
현재 Execution Service 코드에서 COMPLETED를 설정하는 경로는 없지만,
외부에서 직접 `_executions`에 접근하거나 파일에서 로드한 결과가 COMPLETED면 영원히 메모리에 남음.

**수정안**: COMPLETED도 eviction 대상에 추가하거나, SUCCESS와 COMPLETED를 통합

### 5. preexec_fn=os.setsid — 멀티스레드 환경에서 안전하지 않음
**파일**: `vm_executor/vm_executor.py:262`

```python
process = subprocess.Popen(
    cmd,
    ...
    preexec_fn=os.setsid,
)
```

Python 공식 문서 경고: "preexec_fn is not safe to use in the presence of threads."
Orchestrator가 `loop.run_in_executor`로 스레드 풀에서 실행하므로, 이론적으로 deadlock 가능.

**수정안**: Python 3.11+에서는 `process_group=0` 파라미터 사용, 또는 `start_new_session=True`

### 6. sys.path.insert 남용 — 패키지 구조 미비
**파일**: 5개 모듈에서 각각 `sys.path.insert`
- `server.py:28-29`
- `execution_orchestrator.py:21`
- `docker_executor.py:13`
- `safety_guard.py:15`
- `vm_executor.py:21`

경로가 하드코딩되어 있어 디렉토리 구조 변경 시 전부 깨짐.
`import` 순서에 따라 다른 모듈의 같은 이름 파일이 로드될 수 있음.

**수정안**: `pyproject.toml`로 패키지 설치 (`pip install -e .`), `sys.path` 조작 제거

### 7. VM SSH 포트 충돌 — 동시 VM 실행 불가
**파일**: `vm_executor/vm_executor.py:30, 251`

```python
_SSH_PORT = 2222
# ...
"-netdev", f"user,id=net0,hostfwd=tcp::{self._ssh_port}-:22",
```

SSH 포트가 2222로 고정. 2개 이상의 VM을 동시에 시작하면 포트 충돌로 두 번째 QEMU가 실패.
(CRITICAL #1과 연관)

**수정안**: 동적 포트 할당 (0번 포트 바인드 후 OS가 할당한 포트 사용)

---

## MEDIUM — 개선 권장

### 8. SSE 스트리밍 초기 상태 누락 가능
**파일**: `api/server.py:248-251`

```python
if result.status != ExecutionStatus.RUNNING:
    yield f"event: done\ndata: {result.status.value}\n\n"
    return
```

execute()가 매우 빠르게 완료되면, SSE 연결 시점에 이미 RUNNING이 아닌 상태.
클라이언트가 "done" 이벤트만 받고 step 결과를 놓칠 수 있음.

**수정안**: done 이벤트 전에 미전송 step을 한번에 전송

### 9. Docker Executor의 daemon thread 누수
**파일**: `docker_executor/docker_executor.py:207-209`

```python
thread = threading.Thread(target=run, daemon=True)
thread.start()
thread.join(timeout=timeout + _HOST_TIMEOUT_GRACE)

if thread.is_alive():
    return None  # thread가 백그라운드에서 계속 실행됨
```

호스트 타임아웃 시 daemon thread가 종료되지 않고 Docker API 연결을 잡고 있음.
`container.exec_run()`은 취소 불가 — Docker SDK 한계.

**영향**: 반복적 타임아웃 시 스레드/소켓 누수
**완화**: daemon thread이므로 프로세스 종료 시 정리됨, 하지만 장기 실행 시 문제

### 10. vm_pool.py에서 exec_id 경로 검증 없음
**파일**: `vm_executor/vm_pool.py:91`

```python
overlay_path = self._overlay_dir / f"overlay-{exec_id}.qcow2"
```

exec_id가 API 레벨에서는 검증되지만 (`^[a-f0-9\-]{1,64}$`),
VMPool 자체는 검증하지 않음. 직접 호출 시 path traversal 가능:
`exec_id = "../../etc/exploit"` → overlay가 overlay 디렉토리 밖에 생성됨.

**수정안**: VMPool.create_overlay에서도 exec_id 형식 검증

### 11. docker-compose.yml — attacker에 DAC_OVERRIDE + SETUID 조합
**파일**: `docker/docker-compose.yml:60-61`

```yaml
cap_add:
  - DAC_OVERRIDE     # 파일 접근 제어 우회
  - SETUID           # 권한 변경
```

DAC_OVERRIDE는 모든 파일 읽기/쓰기 권한 검사를 우회.
SETUID는 프로세스 UID 변경 허용. 조합하면 컨테이너 내 root 수준 권한.
`no-new-privileges`가 setuid 바이너리를 통한 추가 권한 상승은 방지하지만,
이미 부여된 capability 내에서의 lateral movement는 가능.

**판단**: 공격 시뮬레이션 목적상 의도된 설정이나, 문서에 위험성 명시 필요

### 12. ExecuteRequest에 rate limiting 없음
**파일**: `api/server.py:71-90`

POST /api/execute에 rate limiting이 없어 무한 실행 요청 가능.
각 실행이 Docker 환경을 사용하므로 리소스 고갈 가능.

**수정안**: FastAPI middleware 또는 Orchestrator 레벨에서 동시 실행 수 제한

---

## LOW — 참고 사항

### 13. SUCCESS vs COMPLETED 이중 상태
**파일**: `shared/models.py:28-29`

```python
SUCCESS = "success"
COMPLETED = "completed"
```

Execution Service는 SUCCESS만 사용하고, Core Service는 COMPLETED만 사용할 가능성.
두 서비스 간 결과를 교환할 때 상태 매핑 혼란 예상.

**수정안**: 팀 회의에서 하나로 통일 (SUCCESS 권장 — Execution Service에서 이미 사용 중)

### 14. Playbook의 tests 필드 이름
**파일**: `shared/models.py:95`

```python
tests: list[TestStep] = Field(..., description="공격 단계 목록", min_length=1, max_length=100)
```

`tests`라는 이름이 "테스트 코드"와 혼동될 수 있음. `steps`가 더 직관적.
하지만 MITRE Atomic Red Team의 "atomic test" 용어를 따른 것으로 보이므로 합리적.

### 15. Template variable injection 가능성
**파일**: `common/template_resolver.py`

Playbook 변수 값이 `{{OTHER_VAR}}` 패턴을 포함하면 단일 패스이므로 치환 안 됨 (의도된 동작).
하지만 변수 값에 쉘 메타문자(`; rm -rf /`)가 포함되면 Safety Guard가 치환 후 명령어를 검사하므로 차단됨. 안전.

---

## 아키텍처 요약

```
강점:
✅ 레퍼런스 카운팅 기반 환경 lifecycle 관리
✅ Safety Guard의 쉘 난독화 해제 (escape, subshell, brace expansion)
✅ SSE 실시간 스트리밍 + 중간 결과 반영
✅ Pydantic 모델로 API 입출력 검증
✅ Docker seccomp + capability 제한 (Defense-in-Depth)
✅ 결과 파일 영속화 + 메모리 eviction

약점:
❌ VM 동시성 미지원 (CRITICAL)
❌ VM 네트워크 격리 없음 (CRITICAL)
❌ Safety Guard 인코딩 우회 가능 (eval, base64)
❌ sys.path 조작으로 패키지 구조 취약
❌ 단일 프로세스 아키텍처 (수평 확장 불가)
```
