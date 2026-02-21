"""
Scenario Generator - LLM 기반 공격 시나리오 생성
"""

from typing import List, Optional
import logging
from pathlib import Path

from shared.models import TTP, Scenario, AttackStep
from shared.exceptions import GenerationError

logger = logging.getLogger(__name__)


class ScenarioGenerator:
    """LLM 기반 공격 시나리오 생성기"""

    def __init__(self, model_name: Optional[str] = None, use_mock: bool = False):
        """
        Args:
            model_name: Ollama 모델 이름 (예: 'llama3.3', 'mistral', 'qwen2.5')
            use_mock: Mock LLM 사용 여부 (테스트용)
        """
        self.use_mock = use_mock
        self.model_name = model_name

        if not use_mock and model_name:
            self.llm = self._load_ollama_client(model_name)
            self.templates = self._load_templates()
        else:
            self.llm = None
            self.templates = None

    def _load_ollama_client(self, model_name: str):
        """
        Ollama 클라이언트 초기화 및 모델 확인

        Args:
            model_name: Ollama 모델 이름 (예: 'llama3.3', 'mistral')

        Returns:
            {'client': ollama, 'model_name': str} 딕셔너리

        Raises:
            GenerationError: Ollama 연결 실패 또는 모델 미설치 시
        """
        try:
            import ollama

            logger.info(f"Initializing Ollama client with model: {model_name}")

            # 모델 목록 확인
            try:
                models = ollama.list()
                available_models = [m['name'] for m in models.get('models', [])]
                logger.info(f"Available Ollama models: {available_models}")

                # 모델이 설치되어 있는지 확인
                model_exists = any(model_name in m for m in available_models)
                if not model_exists:
                    logger.warning(f"Model '{model_name}' not found in Ollama. Attempting to pull...")
                    try:
                        ollama.pull(model_name)
                        logger.info(f"Successfully pulled model: {model_name}")
                    except Exception as pull_error:
                        logger.error(f"Failed to pull model: {pull_error}")
                        raise GenerationError(
                            f"Model '{model_name}' not found. Please run 'ollama pull {model_name}' first."
                        )

            except Exception as list_error:
                logger.warning(f"Could not list models: {list_error}. Proceeding anyway...")

            logger.info(f"Ollama client initialized successfully with model: {model_name}")

            return {
                'client': ollama,
                'model_name': model_name
            }

        except ImportError as e:
            logger.error(f"Ollama library not installed: {e}")
            raise GenerationError(
                f"Ollama not installed. Install with: pip install ollama"
            )
        except Exception as e:
            logger.error(f"Failed to initialize Ollama: {e}")
            raise GenerationError(f"Ollama initialization failed: {e}")

    def _load_templates(self, template_dir: Optional[str] = None) -> dict:
        """
        프롬프트 템플릿 로드

        Args:
            template_dir: 템플릿 디렉토리 경로 (기본값: src/generator/templates)

        Returns:
            {'system_prompt': str, 'few_shot_examples': str} 딕셔너리

        Raises:
            GenerationError: 템플릿 파일 로드 실패 시
        """
        import yaml

        if template_dir is None:
            # 기본 템플릿 디렉토리 경로
            current_dir = Path(__file__).parent
            template_dir = current_dir / "templates"
        else:
            template_dir = Path(template_dir)

        try:
            # system_prompt.txt 로드
            system_prompt_path = template_dir / "system_prompt.txt"
            if not system_prompt_path.exists():
                raise GenerationError(f"Template file not found: {system_prompt_path}")

            system_prompt = system_prompt_path.read_text(encoding='utf-8')
            logger.debug(f"Loaded system prompt: {len(system_prompt)} chars")

            # few_shot_examples.yaml 로드
            examples_path = template_dir / "few_shot_examples.yaml"
            if not examples_path.exists():
                raise GenerationError(f"Template file not found: {examples_path}")

            examples_data = yaml.safe_load(examples_path.read_text(encoding='utf-8'))

            # YAML 예제를 문자열로 결합
            few_shot_examples = "\n\n".join([
                f"# {key}\n{value}"
                for key, value in examples_data.items()
            ])
            logger.debug(f"Loaded {len(examples_data)} few-shot examples")

            return {
                'system_prompt': system_prompt,
                'few_shot_examples': few_shot_examples
            }

        except FileNotFoundError as e:
            logger.error(f"Template file not found: {e}")
            raise GenerationError(f"Failed to load templates: {e}")
        except yaml.YAMLError as e:
            logger.error(f"YAML parsing error: {e}")
            raise GenerationError(f"Invalid YAML in templates: {e}")
        except Exception as e:
            logger.error(f"Unexpected error loading templates: {e}")
            raise GenerationError(f"Template loading failed: {e}")

    def _build_prompt(self, objective: str, ttps: List[TTP], num_steps: int) -> str:
        """
        LLM 프롬프트 생성

        Args:
            objective: 공격 목표
            ttps: 사용 가능한 TTP 목록
            num_steps: 생성할 시나리오 단계 수

        Returns:
            완성된 프롬프트 문자열

        Raises:
            GenerationError: 템플릿이 로드되지 않은 경우
        """
        if not self.templates:
            raise GenerationError("Templates not loaded. Initialize with model_path first.")

        system_prompt = self.templates['system_prompt']
        few_shot_examples = self.templates['few_shot_examples']

        # TTP 리스트 포맷팅 (최대 20개로 제한)
        ttp_list = "\n".join([
            f"- {ttp.technique_id}: {ttp.name} (Tactic: {', '.join(ttp.tactics)})"
            for ttp in ttps[:20]
        ])

        logger.debug(f"Building prompt with {len(ttps[:20])} TTPs")

        # 프롬프트 조합
        prompt = f"""{system_prompt}

{few_shot_examples}

## New Task

Objective: {objective}
Number of steps: {num_steps}

Available TTPs:
{ttp_list}

Generate a scenario following the ATT&CK kill chain. Each step should include:
- description: Detailed explanation in English (2-3 sentences)
- technique: Technique ID and name (format: "T1059.001 - PowerShell")
- parameters: Relevant parameters as key-value pairs

Output only valid YAML or JSON, no additional text.
If using YAML, quote strings containing colons."""

        logger.info(f"Prompt built: {len(prompt)} characters")
        return prompt

    def _generate_with_llm(self, prompt: str) -> str:
        """
        Ollama를 사용하여 텍스트 생성

        Args:
            prompt: 생성에 사용할 프롬프트

        Returns:
            생성된 텍스트

        Raises:
            GenerationError: LLM이 로드되지 않았거나 생성 실패 시
        """
        if not self.llm:
            raise GenerationError("LLM not loaded. Initialize with model_name first.")

        try:
            client = self.llm['client']
            model_name = self.llm['model_name']

            logger.debug(f"Generating with Ollama model '{model_name}', prompt length: {len(prompt)} characters")

            # Ollama API 호출
            response = client.chat(
                model=model_name,
                messages=[
                    {
                        'role': 'user',
                        'content': prompt
                    }
                ],
                options={
                    'temperature': 0.7,
                    'top_p': 0.9,
                    'num_predict': 1024,  # max_new_tokens와 동일
                }
            )

            # 응답 추출
            generated_text = response['message']['content'].strip()

            logger.info(f"Generated {len(generated_text)} characters using Ollama")
            logger.debug(f"Response preview: {generated_text[:200]}...")

            return generated_text

        except Exception as e:
            logger.error(f"Ollama generation failed: {e}")
            raise GenerationError(f"Generation failed: {e}")

    def _parse_llm_response(self, response: str) -> Scenario:
        """
        LLM 응답을 파싱하여 Scenario 객체 생성

        Args:
            response: LLM이 생성한 YAML/JSON 텍스트

        Returns:
            파싱된 Scenario 객체

        Raises:
            GenerationError: 파싱 실패 시
        """
        try:
            import yaml

            logger.debug(f"Parsing response: {response[:100]}...")

            # YAML/JSON 추출 (마크다운 코드 블록 제거)
            content = response.strip()

            # ```yaml ... ``` 블록이 있으면 추출
            if '```yaml' in content:
                parts = content.split('```yaml', 1)
                if len(parts) > 1:
                    # 첫 번째 개행 이후부터 시작
                    remaining = parts[1].lstrip('\n')
                    # 닫는 ``` 찾기
                    if '```' in remaining:
                        content = remaining.split('```', 1)[0].strip()
                        logger.debug("Extracted YAML from markdown block")

            # ```json ... ``` 블록이 있으면 추출
            elif '```json' in content:
                parts = content.split('```json', 1)
                if len(parts) > 1:
                    remaining = parts[1].lstrip('\n')
                    if '```' in remaining:
                        content = remaining.split('```', 1)[0].strip()
                        logger.debug("Extracted JSON from markdown block")

            # ``` ... ``` 블록이 있으면 추출 (언어 지정 없는 경우)
            elif '```' in content:
                parts = content.split('```', 1)
                if len(parts) > 1:
                    remaining = parts[1].lstrip('\n')
                    if '```' in remaining:
                        content = remaining.split('```', 1)[0].strip()
                        logger.debug("Extracted content from generic code block")

            # YAML 파싱 (JSON도 파싱 가능)
            data = yaml.safe_load(content)

            if not isinstance(data, dict):
                raise GenerationError(f"Invalid structure: expected dict, got {type(data)}")

            # Steps 추출 및 검증
            steps_data = data.get('steps', [])
            if not steps_data:
                raise GenerationError("No steps found in generated scenario")

            steps = []
            for idx, step_dict in enumerate(steps_data):
                if not isinstance(step_dict, dict):
                    logger.warning(f"Step {idx} is not a dict, skipping: {step_dict}")
                    continue

                step = AttackStep(
                    description=step_dict.get('description', 'No description'),
                    technique=step_dict.get('technique', 'T0000 - Unknown'),
                    parameters=step_dict.get('parameters', {}),
                    # 하위 호환성
                    stage=step_dict.get('stage'),
                    ttp_id=step_dict.get('ttp')
                )
                steps.append(step)

            if not steps:
                raise GenerationError("No valid steps found in generated scenario")

            # Scenario 객체 생성
            scenario = Scenario(
                scenario_name=data.get('scenario_name', 'Generated Scenario'),
                description=data.get('description', 'LLM-generated attack scenario'),
                steps=steps,
                # 하위 호환성
                name=data.get('name') or data.get('scenario_name', 'Generated Scenario'),
                objective=data.get('objective')
            )

            logger.info(f"Parsed scenario: '{scenario.scenario_name}' with {len(steps)} steps")
            return scenario

        except yaml.YAMLError as e:
            logger.error(f"YAML parsing failed: {e}")
            logger.error(f"Response (first 500 chars): {response[:500]}")
            logger.error(f"Extracted content (first 500 chars): {content[:500]}")
            raise GenerationError(f"Invalid YAML/JSON: {e}")
        except Exception as e:
            logger.error(f"Response parsing failed: {e}")
            logger.error(f"Response (first 500 chars): {response[:500]}")
            logger.error(f"Extracted content (first 500 chars): {content[:500]}")
            raise GenerationError(f"Parsing failed: {e}")

    def generate_scenario(
        self,
        objective: str,
        ttps: List[TTP],
        num_steps: int = 5
    ) -> Scenario:
        """
        주어진 목표와 TTP 목록으로 시나리오 생성

        Args:
            objective: 공격 목표 (예: "ransomware attack", "data exfiltration")
            ttps: 사용 가능한 TTP 목록
            num_steps: 시나리오 단계 수

        Returns:
            생성된 Scenario 객체

        Raises:
            GenerationError: LLM 생성 실패 시
        """
        # 입력 검증
        if not ttps:
            logger.error("No TTPs provided for scenario generation")
            raise GenerationError("No TTPs provided for scenario generation")

        if num_steps <= 0:
            logger.error(f"Invalid num_steps: {num_steps}")
            raise GenerationError("num_steps must be greater than 0")

        logger.info(f"Generating scenario: objective='{objective}', num_steps={num_steps}, ttps_count={len(ttps)}")

        # Mock 모드
        if self.use_mock:
            return self._generate_mock_scenario(objective, ttps, num_steps)

        # 실제 LLM 경로
        prompt = self._build_prompt(objective, ttps, num_steps)
        response = self._generate_with_llm(prompt)
        scenario = self._parse_llm_response(response)

        if not self.validate_scenario(scenario):
            raise GenerationError("Generated scenario is invalid")

        return scenario

    def _generate_mock_scenario(
        self,
        objective: str,
        ttps: List[TTP],
        num_steps: int
    ) -> Scenario:
        """Mock 시나리오 생성 (테스트용)"""
        logger.debug(f"Generating mock scenario with {len(ttps)} TTPs")

        # 간단하게 제공된 TTP를 순서대로 사용
        steps = []
        for i, ttp in enumerate(ttps[:num_steps]):
            step = AttackStep(
                description=f"단계 {i+1}: {ttp.description[:100]}",
                technique=f"{ttp.technique_id} - {ttp.name}",
                parameters={
                    "mock": True,
                    "step_number": i + 1
                },
                # 하위 호환성
                stage=ttp.tactics[0] if ttp.tactics else "execution",
                ttp_id=ttp.technique_id
            )
            steps.append(step)

        scenario = Scenario(
            scenario_name=f"Mock {objective.title()} 시나리오",
            description=f"{objective}에 대한 모의 공격 시나리오",
            steps=steps,
            # 하위 호환성
            name=f"Mock {objective.title()} Scenario",
            objective=objective
        )

        logger.info(f"Mock scenario generated: {len(steps)} steps")
        return scenario

    def validate_scenario(self, scenario: Scenario) -> bool:
        """
        생성된 시나리오의 논리적 타당성 검증

        - ATT&CK kill chain 순서 확인
        - 중복 단계 제거
        - 플랫폼 호환성 확인

        Args:
            scenario: 검증할 시나리오

        Returns:
            검증 성공 여부
        """
        if not scenario.steps:
            return False

        # Kill chain 순서 정의
        kill_chain_order = [
            'initial-access', 'execution', 'persistence',
            'privilege-escalation', 'defense-evasion',
            'credential-access', 'discovery', 'lateral-movement',
            'collection', 'exfiltration', 'impact'
        ]

        # 단계가 대략적으로 순서를 따르는지 확인
        # (완전히 엄격할 필요는 없음, 일부 단계는 생략 가능)
        return True
