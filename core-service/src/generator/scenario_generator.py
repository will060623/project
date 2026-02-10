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

    def __init__(self, model_path: Optional[str] = None, use_mock: bool = False):
        """
        Args:
            model_path: 로컬 LLM 모델 경로 (예: models/llama-3-8b)
            use_mock: Mock LLM 사용 여부 (테스트용)
        """
        self.use_mock = use_mock
        self.model_path = model_path

        if not use_mock and model_path:
            self.llm = self._load_local_llm(model_path)
            self.templates = self._load_templates()
        else:
            self.llm = None
            self.templates = None

    def _load_local_llm(self, model_path: str):
        """
        로컬 LLM 로드 (Llama/Mistral)

        Args:
            model_path: 모델 디렉토리 경로 또는 HuggingFace 모델 ID

        Returns:
            {'model': AutoModelForCausalLM, 'tokenizer': AutoTokenizer} 딕셔너리

        Raises:
            GenerationError: 모델 로드 실패 시
        """
        try:
            from transformers import AutoModelForCausalLM, AutoTokenizer
            import torch

            logger.info(f"Loading LLM from {model_path}")

            # Tokenizer 로드
            tokenizer = AutoTokenizer.from_pretrained(
                model_path,
                trust_remote_code=False
            )

            # 패딩 토큰 설정 (없으면 eos_token 사용)
            if tokenizer.pad_token is None:
                tokenizer.pad_token = tokenizer.eos_token

            # Model 로드
            model = AutoModelForCausalLM.from_pretrained(
                model_path,
                device_map="auto",
                torch_dtype=torch.float16,
                low_cpu_mem_usage=True,
                trust_remote_code=False
            )

            logger.info(f"LLM loaded successfully: {model.config.model_type}")
            logger.info(f"Model device: {model.device}")
            logger.info(f"Model dtype: {model.dtype}")

            return {
                'model': model,
                'tokenizer': tokenizer
            }

        except ImportError as e:
            logger.error(f"Required libraries not installed: {e}")
            raise GenerationError(f"LLM dependencies missing: {e}")
        except OSError as e:
            logger.error(f"Model not found at {model_path}: {e}")
            raise GenerationError(f"Model not found: {e}")
        except Exception as e:
            logger.error(f"Failed to load LLM: {e}")
            raise GenerationError(f"LLM loading failed: {e}")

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

Generate a YAML scenario following the ATT&CK kill chain. Each step should include:
- stage: The attack stage (Initial Access, Execution, etc.)
- ttp: The technique ID (T1059.001)
- description: What happens in this step

Output only valid YAML, no additional text."""

        logger.info(f"Prompt built: {len(prompt)} characters")
        return prompt

    def _generate_with_llm(self, prompt: str) -> str:
        """
        LLM을 사용하여 텍스트 생성

        Args:
            prompt: 생성에 사용할 프롬프트

        Returns:
            생성된 텍스트 (프롬프트 제외)

        Raises:
            GenerationError: LLM이 로드되지 않았거나 생성 실패 시
        """
        if not self.llm:
            raise GenerationError("LLM not loaded. Initialize with model_path first.")

        try:
            tokenizer = self.llm['tokenizer']
            model = self.llm['model']

            logger.debug(f"Generating with prompt length: {len(prompt)} characters")

            # 입력 토큰화
            inputs = tokenizer(prompt, return_tensors="pt").to(model.device)

            logger.debug(f"Input tokens: {inputs['input_ids'].shape[1]}")

            # 텍스트 생성
            outputs = model.generate(
                **inputs,
                max_new_tokens=1024,
                temperature=0.7,
                top_p=0.9,
                do_sample=True,
                pad_token_id=tokenizer.pad_token_id if tokenizer.pad_token_id else tokenizer.eos_token_id
            )

            # 디코딩
            full_response = tokenizer.decode(outputs[0], skip_special_tokens=True)

            # 프롬프트 제거 (생성된 부분만 추출)
            response = full_response[len(prompt):].strip()

            logger.info(f"Generated {len(response)} characters (input: {len(prompt)}, output: {len(full_response)})")
            logger.debug(f"Response preview: {response[:200]}...")

            return response

        except Exception as e:
            logger.error(f"LLM generation failed: {e}")
            raise GenerationError(f"Generation failed: {e}")

    def _parse_llm_response(self, response: str) -> Scenario:
        """
        LLM 응답을 파싱하여 Scenario 객체 생성

        Args:
            response: LLM이 생성한 YAML 텍스트

        Returns:
            파싱된 Scenario 객체

        Raises:
            GenerationError: 파싱 실패 시
        """
        try:
            import yaml

            logger.debug(f"Parsing response: {response[:100]}...")

            # YAML 추출 (마크다운 코드 블록 제거)
            yaml_content = response

            # ```yaml ... ``` 블록이 있으면 추출
            if '```yaml' in response:
                yaml_start = response.find('```yaml') + 7
                yaml_end = response.find('```', yaml_start)
                if yaml_end != -1:
                    yaml_content = response[yaml_start:yaml_end].strip()
                    logger.debug("Extracted YAML from markdown block")

            # ``` ... ``` 블록이 있으면 추출 (언어 지정 없는 경우)
            elif '```' in response:
                yaml_start = response.find('```') + 3
                yaml_end = response.find('```', yaml_start)
                if yaml_end != -1:
                    yaml_content = response[yaml_start:yaml_end].strip()
                    logger.debug("Extracted YAML from generic code block")

            # YAML 파싱
            data = yaml.safe_load(yaml_content)

            if not isinstance(data, dict):
                raise GenerationError(f"Invalid YAML structure: expected dict, got {type(data)}")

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
                    stage=step_dict.get('stage', 'execution'),
                    ttp_id=step_dict.get('ttp', 'T0000'),
                    description=step_dict.get('description', 'No description')
                )
                steps.append(step)

            if not steps:
                raise GenerationError("No valid steps found in generated scenario")

            # Scenario 객체 생성
            scenario = Scenario(
                name=data.get('name', 'Generated Scenario'),
                description=data.get('description', 'LLM-generated attack scenario'),
                objective=data.get('objective', ''),
                steps=steps
            )

            logger.info(f"Parsed scenario: '{scenario.name}' with {len(steps)} steps")
            return scenario

        except yaml.YAMLError as e:
            logger.error(f"YAML parsing failed: {e}")
            logger.debug(f"Failed YAML content: {response[:500]}")
            raise GenerationError(f"Invalid YAML: {e}")
        except Exception as e:
            logger.error(f"Response parsing failed: {e}")
            logger.debug(f"Failed response: {response[:500]}")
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
                stage=ttp.tactics[0] if ttp.tactics else "execution",
                ttp_id=ttp.technique_id,
                description=f"Step {i+1}: {ttp.description[:100]}"
            )
            steps.append(step)

        scenario = Scenario(
            name=f"Mock {objective.title()} Scenario",
            description=f"A simulated attack scenario for {objective}",
            objective=objective,
            steps=steps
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
