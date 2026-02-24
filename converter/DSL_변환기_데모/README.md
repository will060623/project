# DSL Converter for Cyber Attack Scenarios

LLM이 TTP(Tactics, Techniques, and Procedures) 기반 자연어로 작성한 사이버 공격 시나리오를 YAML/JSON DSL로 변환하는 도구입니다.

## 🌟 Features

- **MITRE ATT&CK 기반**: ATT&CK Technique ID와 Tactic 자동 매핑
- **다양한 입력 형식**: 자유 서술형 텍스트(.txt) 및 구조화된 JSON(.json) 지원
- **다양한 출력 형식**: YAML, JSON, 또는 둘 다 출력 가능
- **선형 시나리오**: 순차적 공격 체인을 명확하게 표현
- **자동 파라미터 추출**: 파일명, URL, 명령어 등 기술적 세부사항 자동 추출

## 📋 Requirements

- Python 3.7+
- PyYAML 6.0.1+

## 🚀 Installation

```bash
# 저장소 클론 또는 다운로드
cd DSL_convertor_demo

# 의존성 설치
pip install -r requirements.txt
```

## 💻 Usage

### 기본 사용법

```bash
# 텍스트 파일을 YAML로 변환 (기본)
python converter.py examples/input_sample.txt

# JSON 출력
python converter.py examples/input_sample.txt --format json

# 출력 파일 경로 지정
python converter.py examples/input_sample.txt -o attack_scenario.yaml

# YAML과 JSON 둘 다 출력
python converter.py examples/input_sample.txt --format both -o scenario
# → scenario.yaml, scenario.json 생성

# JSON 입력 파일 처리
python converter.py examples/input_sample.json --format yaml
```

### CLI Options

```
positional arguments:
  input                 입력 파일 경로 (.txt, .md, 또는 .json)

optional arguments:
  -h, --help            도움말 표시
  -f {yaml,json,both}, --format {yaml,json,both}
                        출력 형식 (기본값: yaml)
  -o OUTPUT, --output OUTPUT
                        출력 파일 경로 (--format both 사용 시 확장자 제외)
  -v, --version         버전 정보 표시
```

## 📝 Input Format Examples

### 1. 자유 서술형 텍스트 (.txt)

```text
시나리오: APT 그룹의 타겟 공격

먼저 초기 침투를 위해 피싱 메일을 발송합니다(T1566.001 - Phishing: Spearphishing Attachment).
공격자는 악성 매크로가 포함된 Excel 문서를 첨부하여 재무팀 직원에게 전송합니다.
파일명은 "2024_Q4_Budget.xlsx"입니다.

사용자가 문서를 열고 매크로를 활성화하면 악성 코드가 실행됩니다(T1204.002 - User Execution: Malicious File).
PowerShell 스크립트가 실행되며 명령어는 "powershell.exe -ExecutionPolicy Bypass -File C:\Temp\stage1.ps1"입니다.
```

### 2. 구조화된 JSON (.json)

```json
{
  "scenario_name": "APT 그룹의 타겟 공격",
  "description": "재무팀을 대상으로 한 표적 공격 시뮬레이션",
  "steps": [
    {
      "description": "피싱 메일을 발송합니다. 공격자는 악성 매크로가 포함된 Excel 문서를 첨부하여 재무팀 직원에게 전송합니다.",
      "technique": "T1566.001 - Phishing: Spearphishing Attachment",
      "parameters": {
        "filename": "2024_Q4_Budget.xlsx",
        "target": "finance team"
      }
    }
  ]
}
```

## 📤 Output Format

### YAML Output

```yaml
metadata:
  name: "APT 그룹의 타겟 공격"
  description: "재무팀을 대상으로 한 표적 공격 시뮬레이션"
  author: "LLM Generated"
  created_at: "2024-01-15T10:30:00Z"
  severity: "high"
  scenario_type: "linear"

attack_chain:
  - step: 1
    name: "Initial Access"
    tactic: "TA0001"
    technique:
      id: "T1566.001"
      name: "Phishing: Spearphishing Attachment"
    description: "피싱 메일을 발송합니다..."
    parameters:
      filename: "2024_Q4_Budget.xlsx"
      target: "finance team"
```

### JSON Output

```json
{
  "metadata": {
    "name": "APT 그룹의 타겟 공격",
    "description": "재무팀을 대상으로 한 표적 공격 시뮬레이션",
    "author": "LLM Generated",
    "created_at": "2024-01-15T10:30:00Z",
    "severity": "high",
    "scenario_type": "linear"
  },
  "attack_chain": [
    {
      "step": 1,
      "name": "Initial Access",
      "tactic": "TA0001",
      "technique": {
        "id": "T1566.001",
        "name": "Phishing: Spearphishing Attachment"
      },
      "description": "피싱 메일을 발송합니다...",
      "parameters": {
        "filename": "2024_Q4_Budget.xlsx",
        "target": "finance team"
      }
    }
  ]
}
```

## 🏗️ Project Structure

```
DSL_convertor_demo/
├── converter.py              # 메인 CLI 도구
├── parser/
│   ├── __init__.py
│   ├── txt_parser.py         # 텍스트 파일 파서
│   └── json_parser.py        # JSON 파일 파서
├── exporter/
│   ├── __init__.py
│   ├── yaml_exporter.py      # YAML 출력기
│   └── json_exporter.py      # JSON 출력기
├── examples/
│   ├── input_sample.txt      # 예시 입력 (텍스트)
│   └── input_sample.json     # 예시 입력 (JSON)
├── requirements.txt          # Python 의존성
└── README.md                 # 이 파일
```

## 🎯 Supported MITRE ATT&CK Techniques

변환기는 다음 Tactics를 자동으로 매핑합니다:

- **TA0001**: Initial Access
- **TA0002**: Execution
- **TA0003**: Persistence
- **TA0004**: Privilege Escalation
- **TA0005**: Defense Evasion
- **TA0006**: Credential Access
- **TA0007**: Discovery
- **TA0008**: Lateral Movement
- **TA0009**: Collection
- **TA0010**: Exfiltration
- **TA0011**: Command and Control
- **TA0040**: Impact

## 🔧 Customization

### Technique-Tactic 매핑 추가

새로운 Technique을 추가하려면 `parser/txt_parser.py`와 `parser/json_parser.py`의 `TECHNIQUE_TO_TACTIC` 딕셔너리를 수정하세요:

```python
TECHNIQUE_TO_TACTIC = {
    'T1234': 'TA0001',  # 새로운 Technique 추가
    # ...
}
```

## 🐛 Troubleshooting

### "No attack steps were extracted" 경고

- **원인**: 입력 텍스트에서 MITRE ATT&CK Technique ID(T####.###)를 찾을 수 없음
- **해결책**: Technique ID가 올바른 형식(예: T1566.001)으로 포함되어 있는지 확인

### 파라미터가 추출되지 않음

- **원인**: 파일명, 명령어 등이 따옴표로 감싸지지 않음
- **해결책**: 기술적 세부사항은 큰따옴표("")나 작은따옴표('')로 감싸기

## 📄 License

MIT License

## 🤝 Contributing

버그 리포트나 기능 제안은 이슈를 통해 제출해주세요.

## 📧 Contact

프로젝트 관련 문의: [Your Email]

---

**Note**: 이 도구는 MITRE ATT&CK 프레임워크를 기반으로 하며, 교육 및 연구 목적으로 사용되어야 합니다.
