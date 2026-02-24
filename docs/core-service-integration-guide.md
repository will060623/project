# Core Service → Execution Service 통합 가이드

> **대상**: 김가경, 김민석 (Core Service 팀)
> **작성일**: 2026-02-24
> **작성자**: 최동진 (Execution Service 담당)

---

## 1. 현재 상태 분석

### Core Service가 가진 것

```
ScenarioGenerator.generate_scenario(objective, ttps, num_steps)
    → Scenario(name, description, objective, steps: List[AttackStep])
        → AttackStep(stage, ttp_id, description)  # ← 여기까지만 있음
```

**문제:** `AttackStep`에는 `description`(설명)만 있고, 실제 실행할 **명령어(`command`)**가 없다.

### Execution Service가 기대하는 것

```
POST /api/execute 에 보낼 JSON:
{
  "playbook": {
    "scenario": "시나리오 이름",
    "tests": [
      {
        "technique": "T1190",
        "command": "curl -s 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=id'",
        "target": "attacker",
        "execution_mode": "docker",
        "expected_output": "uid="
      }
    ],
    "variables": {}
  }
}
```

### 갭

| 필드 | Core (현재) | Execution (필요) | 해결 방법 |
|------|------------|-----------------|-----------|
| 시나리오 이름 | `Scenario.name` | `Playbook.scenario` | 필드명 매핑만 |
| 테크닉 ID | `AttackStep.ttp_id` | `TestStep.technique` | 필드명 매핑만 |
| **실행 명령어** | **없음** | `TestStep.command` | **LLM이 생성해야 함** |
| 대상 | 없음 | `TestStep.target` | **LLM이 지정해야 함** |
| 실행 환경 | 없음 | `TestStep.execution_mode` | 기본값 `docker` 사용 가능 |
| 출력 검증 | 없음 | `TestStep.expected_output` | LLM이 생성하면 좋음 (선택) |

---

## 2. 구현 방법: Converter 추가

Core Service에 `PlaybookConverter` 클래스를 추가하여, LLM 출력을 Execution Service가 받을 수 있는 형식으로 변환한다.

### 방법 A: LLM이 직접 Playbook 형식으로 생성 (권장)

LLM 프롬프트를 수정하여 `AttackStep`(설명만) 대신 **실행 가능한 명령어**를 포함한 Playbook YAML을 바로 생성한다.

**변경할 파일:** `core-service/src/generator/scenario_generator.py`

LLM 프롬프트에 추가할 내용 (시스템 프롬프트 또는 few-shot 예제):

```
You must generate a Playbook YAML with executable shell commands.
Each step MUST include:
- technique: MITRE ATT&CK Technique ID (e.g., T1190)
- command: The exact bash command to execute
- target: "attacker" or "victim" (who runs the command)
- expected_output: regex pattern to verify success (optional but recommended)

Environment variables (MUST use these, never hardcode IPs):
- {{VICTIM_IP}} = victim machine IP
- {{ATTACKER_IP}} = attacker machine IP
- {{VICTIM_USER}} / {{VICTIM_PASSWORD}} = SSH credentials (victim / password123)
- {{ROOT_PASSWORD}} = root password (toor)
- {{LOOT_DIR}} = data collection path (/tmp/loot)
- {{SUBNET}} = internal network (10.10.0.0/24)
- {{SSH_PORT}}=22, {{HTTP_PORT}}=80, {{FTP_PORT}}=21
- {{ATTACKER_HTTP_PORT}}=8080 (C2 receiver server)

Available attack infrastructure:
- Attacker C2 server: http://{{ATTACKER_IP}}:{{ATTACKER_HTTP_PORT}}/ (receives POST file uploads)
- Victim vulnerable web: http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=<command> (command injection)
- Victim file upload: curl -X POST http://{{VICTIM_IP}}/cgi-bin/upload.sh --data-binary @<file>

Rules:
- NEVER hardcode IP addresses. Use {{VARIABLE}} templates.
- NEVER use external URLs (isolated network, no internet access).
- Use "service" instead of "systemctl" (no systemd in Docker).
- NEVER hide failures with "|| echo" or "; echo" patterns.
- Write idempotent commands (safe to run multiple times).

Output format (YAML only, no markdown):

scenario: "scenario name"
tests:
  - technique: T1190
    command: "curl -s 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=id'"
    target: attacker
    expected_output: "uid="
  - technique: T1082
    command: "uname -a && cat /etc/os-release"
    target: victim
    expected_output: "Linux"
```

**파싱 변경:** `_parse_llm_response()`에서 `AttackStep` 대신 Playbook 형식 dict를 반환하도록 수정한다.

### 방법 B: 2단계 변환 (Scenario → Playbook)

기존 Scenario 생성은 유지하고, 별도의 Converter에서 LLM을 한 번 더 호출하여 명령어를 생성한다.

```python
# core-service/src/converter/playbook_converter.py

class PlaybookConverter:
    """Scenario → Playbook 변환 (LLM 기반 명령어 생성)"""

    def convert(self, scenario: Scenario) -> dict:
        """
        Scenario의 각 AttackStep을 실행 가능한 TestStep으로 변환.

        Returns:
            Execution Service POST /api/execute 요청 JSON dict
        """
        tests = []
        for step in scenario.steps:
            # LLM에게 step.description을 주고 실행 가능한 명령어를 생성하게 함
            command_info = self._generate_command(step)
            tests.append(command_info)

        return {
            "playbook": {
                "scenario": scenario.name,
                "tests": tests,
                "variables": {},  # 기본값 사용 시 빈 dict
            }
        }
```

> **추천:** 방법 A가 더 단순하다. LLM 호출이 1번이면 충분하고, 중간 변환 단계가 없어 오류 가능성이 낮다.

---

## 3. Execution Service API 사용법

### 3-1. Playbook 실행

```python
import requests

# Execution Service 주소
EXEC_URL = "http://localhost:5001"

# Playbook 실행 요청
response = requests.post(f"{EXEC_URL}/api/execute", json={
    "playbook": {
        "scenario": "리눅스 웹 서버 침투",
        "tests": [
            {
                "technique": "T1190",
                "command": "curl -s 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=id'",
                "target": "attacker",
                "execution_mode": "docker",
                "expected_output": "uid="
            },
            {
                "technique": "T1082",
                "command": "uname -a",
                "target": "victim",
                "expected_output": "Linux"
            }
        ],
        "variables": {}
    },
    "options": {
        "timeout": 300,
        "cleanup": True
    },
    "variables": {}
})

result = response.json()
print(result["exec_id"])      # "a1b2c3d4-..."
print(result["status"])        # "success" / "failed"
for step in result["steps"]:
    print(f"  {step['technique']}: {step['status']} - {step['output'][:50]}")
```

### 3-2. 실행 상태 조회 (비동기 실행 시)

```python
# 실행 상태 폴링
exec_id = result["exec_id"]
status = requests.get(f"{EXEC_URL}/api/status/{exec_id}").json()
print(status["status"])  # "running" / "success" / "failed"
```

### 3-3. 실시간 로그 (SSE)

```python
# Server-Sent Events로 실시간 로그 수신
import sseclient  # pip install sseclient-py

response = requests.get(f"{EXEC_URL}/api/logs/{exec_id}/stream", stream=True)
client = sseclient.SSEClient(response)
for event in client.events():
    if event.event == "step":
        step = json.loads(event.data)
        print(f"[{step['technique']}] {step['status']}: {step['output'][:50]}")
    elif event.event == "done":
        print(f"실행 완료: {event.data}")
        break
```

### 3-4. 환경 제어

```python
# Docker 환경 시작 (실행 전 필요 시)
requests.post(f"{EXEC_URL}/api/environments/setup")

# 환경 상태 확인
env = requests.get(f"{EXEC_URL}/api/environments").json()
print(env["environments"][0]["status"])  # "running" / "stopped"

# 환경 정리
requests.delete(f"{EXEC_URL}/api/environments/docker-default")
```

---

## 4. 전체 API 스펙

| Method | Endpoint | 설명 | 요청 | 응답 |
|--------|----------|------|------|------|
| `POST` | `/api/execute` | Playbook 실행 | `ExecuteRequest` JSON | `ExecutionResult` JSON |
| `GET` | `/api/status/{exec_id}` | 실행 상태 조회 | - | `ExecutionResult` JSON |
| `DELETE` | `/api/executions/{exec_id}` | 실행 중단 | - | 상태 메시지 |
| `GET` | `/api/environments` | 환경 목록 | - | 환경 정보 |
| `POST` | `/api/environments/setup` | Docker 환경 시작 | - | 상태 메시지 |
| `DELETE` | `/api/environments/{id}` | 환경 정리 | - | 상태 메시지 |
| `GET` | `/api/logs/{exec_id}` | 실행 로그 조회 | - | 스텝별 결과 |
| `GET` | `/api/logs/{exec_id}/stream` | SSE 실시간 로그 | - | `text/event-stream` |
| `GET` | `/health` | 헬스 체크 | - | `{"status": "ok"}` |

> **OpenAPI 문서:** Execution Service 실행 후 `http://localhost:5001/docs` 에서 Swagger UI로 확인 가능

---

## 5. 데이터 모델 상세

### ExecuteRequest (요청)

```json
{
  "playbook": {
    "scenario": "시나리오 이름 (필수, 최대 200자)",
    "tests": [                          // 필수, 1~100개
      {
        "technique": "T1190",           // 필수, ATT&CK ID, 최대 20자
        "executor": "bash",             // 선택, 기본 "bash"
        "command": "실행할 명령어",       // 필수, 최대 10000자
        "target": "victim",             // 선택, "victim" 또는 "attacker", 기본 "victim"
        "execution_mode": "docker",     // 선택, "docker"/"vm"/"auto"/null, 기본 자동선택
        "expected_output": "regex패턴"   // 선택, 출력 검증 정규식
      }
    ],
    "variables": {                      // 선택, 기본값 덮어쓰기
      "VICTIM_IP": "192.168.1.100"
    }
  },
  "options": {                          // 선택
    "timeout": 300,                     // 전체 타임아웃(초), 1~3600, 기본 300
    "cleanup": true                     // 실행 후 환경 정리, 기본 true
  },
  "variables": {                        // 선택, playbook.variables보다 우선
    "VICTIM_IP": "172.16.0.5"
  }
}
```

**변수 우선순위:** `request.variables` > `playbook.variables` > 기본값 (config.py)

### ExecutionResult (응답)

```json
{
  "exec_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "scenario": "시나리오 이름",
  "status": "success",
  "started_at": "2026-02-24T12:00:00Z",
  "finished_at": "2026-02-24T12:01:30Z",
  "steps": [
    {
      "technique": "T1190",
      "command": "curl -s 'http://10.10.0.3/cgi-bin/cmd.sh?cmd=id'",
      "execution_mode": "docker",
      "status": "success",
      "output": "uid=33(www-data) gid=33(www-data) groups=33(www-data)",
      "error": "",
      "duration_seconds": 1.23
    }
  ],
  "total_duration_seconds": 90.5
}
```

### 상태 값

| status | 의미 |
|--------|------|
| `success` | 전체 성공 (모든 스텝 성공) |
| `failed` | 하나 이상 실패 |
| `blocked` | Safety Guard에 의해 차단 |
| `timeout` | 타임아웃 |
| `cancelled` | 사용자 취소 |
| `running` | 실행 중 (비동기 조회 시) |

---

## 6. 최소 동작 예제 (복사해서 바로 테스트)

Execution Service가 실행 중이고 Docker 환경이 활성화된 상태에서:

```python
"""Core Service에서 Execution Service를 호출하는 최소 예제."""
import requests
import json

EXEC_URL = "http://localhost:5001"

# 1. 환경 시작
requests.post(f"{EXEC_URL}/api/environments/setup")

# 2. 간단한 Playbook 실행
result = requests.post(f"{EXEC_URL}/api/execute", json={
    "playbook": {
        "scenario": "Core Service 연동 테스트",
        "tests": [
            {
                "technique": "T1082",
                "command": "uname -a",
                "target": "victim",
                "expected_output": "Linux"
            }
        ]
    }
}).json()

# 3. 결과 확인
print(json.dumps(result, indent=2, ensure_ascii=False))

# 예상 출력:
# {
#   "exec_id": "...",
#   "status": "success",
#   "steps": [
#     {
#       "technique": "T1082",
#       "command": "uname -a",
#       "status": "success",
#       "output": "Linux sim-victim 5.15.0 ...",
#       ...
#     }
#   ]
# }
```

---

## 7. 자주 묻는 질문

### Q: Docker 환경을 먼저 시작해야 하나요?
**A:** 아니요. `POST /api/execute`를 호출하면 Orchestrator가 자동으로 Docker 환경을 시작합니다. 환경이 이미 실행 중이면 재사용합니다.

### Q: execution_mode를 생략하면?
**A:** Orchestrator가 자동 선택합니다. 대부분의 명령은 Docker에서 실행됩니다. `insmod`, `modprobe` 등 커널 관련 명령만 VM으로 라우팅됩니다. 특별한 이유가 없으면 생략하거나 `"docker"`를 지정하세요.

### Q: 위험한 명령어를 보내면?
**A:** Safety Guard가 자동으로 차단합니다. `rm -rf /`, fork bomb, `mkfs` 등은 `BLOCKED` 상태로 기록되고, 나머지 스텝은 계속 실행됩니다. 호스트는 안전합니다.

### Q: variables를 보내지 않으면?
**A:** 기본값이 사용됩니다 (VICTIM_IP=10.10.0.3, ATTACKER_IP=10.10.0.2 등). 표준 Docker 환경이면 variables 없이도 동작합니다.

### Q: expected_output을 꼭 넣어야 하나요?
**A:** 선택 사항입니다. 없으면 exit code만으로 성공/실패를 판단합니다. 있으면 exit code 0이어도 출력에 패턴이 없으면 FAILED 처리됩니다. 정확한 검증을 위해 **넣는 것을 권장**합니다.

### Q: LLM이 생성한 YAML을 검증하는 방법?
**A:** Execution Service에 보내기 전에 `shared.models.Playbook`으로 파싱해보세요:
```python
from shared.models import Playbook
try:
    playbook = Playbook(**yaml_data)
    print(f"Valid: {len(playbook.tests)} steps")
except Exception as e:
    print(f"Invalid: {e}")
```

### Q: Execution Service는 어떻게 실행하나요?
```bash
cd ~/attack-simulator/execution-service
sudo service docker start  # WSL에서 Docker 데몬 시작
uvicorn src.api.server:app --host 0.0.0.0 --port 5001
```

---

## 8. 요약: Core Service가 해야 할 것

1. **LLM 프롬프트 수정** — `stage/ttp/description` 대신 `technique/command/target/expected_output` 형식의 YAML을 생성하도록 변경
2. **프롬프트에 템플릿 변수 목록 포함** — IP 하드코딩 방지 (섹션 2의 프롬프트 참고)
3. **파서 수정** — LLM 응답을 `Playbook` dict로 파싱
4. **HTTP 호출** — `requests.post("http://localhost:5001/api/execute", json=playbook_dict)`
5. (선택) **결과 표시** — SSE 스트리밍으로 실시간 결과 수신

기존 `Scenario` / `AttackStep` 모델은 **그대로 유지**해도 됩니다. Converter를 중간에 두거나, LLM이 직접 Playbook 형식을 출력하게 하면 됩니다.
