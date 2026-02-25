# Ollama LLM 연동 가이드

이 문서는 LAB_PROJECT의 Scenario Generator에 Ollama를 연동하는 방법을 설명합니다.

## 1. Ollama 설치

### Linux
```bash
curl -fsSL https://ollama.ai/install.sh | sh
```

### macOS
```bash
brew install ollama
```

또는 [Ollama 공식 사이트](https://ollama.ai/download)에서 설치 프로그램 다운로드

### Windows
[Ollama 공식 사이트](https://ollama.ai/download)에서 설치 프로그램 다운로드

## 2. Ollama 서비스 시작

### Linux (systemd)
```bash
# 서비스 시작
sudo systemctl start ollama

# 부팅 시 자동 시작
sudo systemctl enable ollama

# 상태 확인
sudo systemctl status ollama
```

### macOS / Windows
설치 후 자동으로 백그라운드 서비스로 실행됩니다.

### 수동 실행 (개발 모드)
```bash
ollama serve
```

## 3. LLM 모델 다운로드

### 추천 모델

#### Llama 3.3 (70B) - 가장 강력
```bash
ollama pull llama3.3
```

#### Llama 3.2 (3B) - 빠르고 가벼움
```bash
ollama pull llama3.2
```

#### Mistral (7B) - 균형잡힌 성능
```bash
ollama pull mistral
```

#### Qwen 2.5 (7B/14B) - 한국어 지원 우수
```bash
ollama pull qwen2.5:7b
ollama pull qwen2.5:14b
```

### 모델 목록 확인
```bash
# 설치된 모델 목록
ollama list

# 실행 중인 모델 확인
ollama ps
```

## 4. Python 패키지 설치

```bash
cd /data/cddpt/lab_project/core-service
pip install -r requirements.txt
```

requirements.txt에 `ollama==0.4.4`가 포함되어 있습니다.

## 5. 사용 방법

### 5.1 기본 사용 예제

```python
from core_service.src.generator.scenario_generator import ScenarioGenerator
from shared.models import TTP

# 1. Generator 초기화
generator = ScenarioGenerator(
    model_name="llama3.3",  # 또는 "mistral", "qwen2.5:7b"
    use_mock=False
)

# 2. TTP 목록 준비
ttps = [
    TTP(
        technique_id="T1059.004",
        name="Unix Shell",
        tactics=["execution"],
        platforms=["Linux"],
        description="Adversaries may abuse Unix shell commands..."
    ),
    # ... 더 많은 TTP
]

# 3. 시나리오 생성
scenario = generator.generate_scenario(
    objective="privilege escalation on Linux server",
    ttps=ttps,
    num_steps=5
)

# 4. 결과 출력
print(f"Scenario: {scenario.name}")
for step in scenario.steps:
    print(f"  - {step.ttp_id}: {step.description}")
```

### 5.2 테스트 스크립트 실행

```bash
cd /data/cddpt/lab_project

# TTP 데이터베이스 생성 (첫 실행 시만)
python generate_ttp_database.py

# Ollama 기반 시나리오 생성 테스트
python core-service/examples/test_ollama_generator.py
```

## 6. 모델 선택 가이드

| 모델 | 크기 | 속도 | 품질 | 추천 용도 |
|------|------|------|------|-----------|
| **llama3.3** | 70B | 느림 | 최고 | 프로덕션, 고품질 시나리오 |
| **llama3.2** | 3B | 매우 빠름 | 양호 | 개발/테스트, 빠른 반복 |
| **mistral** | 7B | 빠름 | 우수 | 균형잡힌 성능 |
| **qwen2.5:7b** | 7B | 빠름 | 우수 | 한국어 프롬프트 사용 시 |
| **qwen2.5:14b** | 14B | 보통 | 우수 | 한국어 + 높은 품질 |

## 7. 성능 최적화

### GPU 사용 (NVIDIA)
Ollama는 자동으로 NVIDIA GPU를 감지하고 사용합니다.

```bash
# GPU 사용 확인
nvidia-smi

# Ollama GPU 사용 확인
ollama ps
```

### 메모리 부족 시
더 작은 모델 사용:
```bash
ollama pull llama3.2        # 3B (2GB RAM)
ollama pull mistral         # 7B (4GB RAM)
ollama pull llama3.3:70b    # 70B (40GB RAM - GPU 권장)
```

### 동시 실행 제한
Ollama는 기본적으로 한 번에 하나의 모델만 로드합니다. 메모리가 충분하면 설정 변경 가능합니다.

## 8. 트러블슈팅

### 문제: "connection refused" 오류
```bash
# Ollama 서비스 확인
systemctl status ollama

# 수동 실행
ollama serve
```

### 문제: 모델을 찾을 수 없음
```bash
# 모델 다시 다운로드
ollama pull llama3.3

# 설치된 모델 확인
ollama list
```

### 문제: 생성이 너무 느림
- GPU가 사용되는지 확인: `nvidia-smi`
- 더 작은 모델 사용: `llama3.2` (3B)
- `num_predict` 값을 줄임 (scenario_generator.py의 옵션)

### 문제: Out of Memory
- 더 작은 모델 사용
- 다른 프로그램 종료
- Swap 메모리 늘리기

## 9. 이전 구현과의 차이

### Before (HuggingFace Transformers)
```python
generator = ScenarioGenerator(
    model_path="meta-llama/Llama-3-8B",  # HuggingFace 모델 경로
    use_mock=False
)
```

**문제점:**
- 모델 다운로드/로드가 복잡
- 메모리 관리 수동
- GPU 설정 복잡
- transformers, torch, accelerate 등 대용량 패키지 필요

### After (Ollama)
```python
generator = ScenarioGenerator(
    model_name="llama3.3",  # Ollama 모델 이름
    use_mock=False
)
```

**장점:**
- 모델 관리 간편 (`ollama pull`)
- 자동 메모리 관리
- 자동 GPU 감지
- 가벼운 `ollama` 패키지만 필요
- HTTP API 기반으로 더 안정적

## 10. API 엔드포인트 (고급)

Ollama는 기본적으로 `http://localhost:11434`에서 실행됩니다.

### REST API 직접 호출
```bash
curl http://localhost:11434/api/generate -d '{
  "model": "llama3.3",
  "prompt": "Generate an attack scenario...",
  "stream": false
}'
```

### Python에서 직접 API 호출
```python
import requests

response = requests.post('http://localhost:11434/api/generate', json={
    'model': 'llama3.3',
    'prompt': 'Your prompt here',
    'stream': False
})

print(response.json()['response'])
```

## 11. 추가 리소스

- [Ollama 공식 문서](https://github.com/ollama/ollama)
- [Ollama Python 라이브러리](https://github.com/ollama/ollama-python)
- [모델 라이브러리](https://ollama.ai/library)
- [Llama 3 모델 카드](https://ollama.ai/library/llama3)
- [Mistral 모델 카드](https://ollama.ai/library/mistral)

## 12. 프로덕션 체크리스트

- [ ] Ollama 서비스가 시스템 부팅 시 자동 시작되도록 설정
- [ ] 적절한 모델 선택 (성능 vs 품질 트레이드오프)
- [ ] GPU 사용 확인 (가능한 경우)
- [ ] 로그 레벨 설정 (INFO 또는 WARNING)
- [ ] 시나리오 생성 타임아웃 설정
- [ ] 에러 핸들링 및 재시도 로직
- [ ] 생성된 시나리오 검증 로직 활성화
