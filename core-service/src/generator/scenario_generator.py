"""
Scenario Generator - LLM 기반 공격 시나리오 생성
"""

from typing import List, Optional
import re
import logging
from pathlib import Path

from shared.models import TTP, Scenario, AttackStep
from shared.exceptions import GenerationError

logger = logging.getLogger(__name__)


class ScenarioGenerator:
    """LLM 기반 공격 시나리오 생성기"""

    def __init__(self, model_name: Optional[str] = None, api_key: Optional[str] = None):
        """
        Args:
            model_name: Groq 모델 이름 (예: 'llama-3.3-70b-versatile', 'mixtral-8x7b-32768')
            api_key: Groq API 키 (미지정 시 GROQ_API_KEY 환경변수 사용)
        """
        self.model_name = model_name

        if model_name:
            self.llm = self._load_groq_client(model_name, api_key)
            self.templates = self._load_templates()
        else:
            self.llm = None
            self.templates = None

    def _load_groq_client(self, model_name: str, api_key: Optional[str] = None):
        """
        Groq 클라이언트 초기화

        Args:
            model_name: Groq 모델 이름
            api_key: Groq API 키 (미지정 시 GROQ_API_KEY 환경변수 사용)

        Returns:
            {'client': Groq, 'model_name': str} 딕셔너리

        Raises:
            GenerationError: Groq 연결 실패 시
        """
        try:
            from groq import Groq
            import os

            key = api_key or os.environ.get("GROQ_API_KEY")
            if not key:
                raise GenerationError(
                    "Groq API key not found. Set GROQ_API_KEY environment variable or pass api_key parameter."
                )

            client = Groq(api_key=key)
            logger.info(f"Groq client initialized with model: {model_name}")

            return {
                'client': client,
                'model_name': model_name
            }

        except ImportError:
            raise GenerationError("Groq library not installed. Install with: pip install groq")
        except GenerationError:
            raise
        except Exception as e:
            raise GenerationError(f"Groq initialization failed: {e}")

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
        except GenerationError:
            raise  # 내부 GenerationError는 그대로 전파
        except Exception as e:
            logger.error(f"Unexpected error loading templates: {e}")
            raise GenerationError(f"Template loading failed: {e}")

    def _build_prompt(self, objective: str, ttps: List[TTP], num_steps: int, platform: Optional[str] = None) -> tuple:
        """
        LLM 프롬프트 생성

        Args:
            objective: 공격 목표
            ttps: 사용 가능한 TTP 목록
            num_steps: 생성할 시나리오 단계 수
            platform: 대상 플랫폼 (예: 'Linux', 'Windows'). 지정 시 해당 플랫폼 TTP만 사용

        Returns:
            (system_prompt, user_prompt) 튜플

        Raises:
            GenerationError: 템플릿이 로드되지 않은 경우
        """
        if not self.templates:
            raise GenerationError("Templates not loaded. Initialize with model_name first.")

        system_prompt = self.templates['system_prompt']
        few_shot_examples = self.templates['few_shot_examples']

        # 플랫폼 필터링
        if platform:
            filtered = [t for t in ttps if any(p.lower() == platform.lower() for p in t.platforms)]
            if filtered:
                ttps = filtered
                logger.debug(f"Filtered to {len(ttps)} TTPs for platform '{platform}'")
            else:
                logger.warning(f"No TTPs found for platform '{platform}', using all TTPs")

        # TTP 리스트 포맷팅
        ttp_list = "\n".join([
            f"- {ttp.technique_id}: {ttp.name} (Tactic: {', '.join(ttp.tactics)})"
            + (f"\n  Description: {ttp.description[:300]}" if ttp.description else "")
            for ttp in ttps
        ])

        logger.debug(f"Building prompt with {len(ttps)} TTPs")

        platform_line = f"Target Platform: {platform}\n" if platform else ""

        user_prompt = f"""{few_shot_examples}

## New Task

Objective: {objective}
{platform_line}Number of steps: {num_steps}

Available TTPs:
{ttp_list}

Generate a scenario following the ATT&CK kill chain. Each step should include:
- description: Detailed explanation in English (2-3 sentences)
- technique: Technique ID and name (format: "T1059.001 - PowerShell")
- parameters: Relevant parameters as key-value pairs

Output only valid YAML or JSON, no additional text.
If using YAML, quote strings containing colons."""

        logger.info(f"Prompt built: system={len(system_prompt)} chars, user={len(user_prompt)} chars")
        return system_prompt, user_prompt

    def _generate_with_llm(self, prompt: tuple) -> str:
        """
        Ollama를 사용하여 텍스트 생성

        Args:
            prompt: (system_prompt, user_prompt) 튜플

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
            system_prompt, user_prompt = prompt

            logger.debug(f"Generating with Groq model '{model_name}', prompt length: {len(system_prompt) + len(user_prompt)} characters")

            # Groq API 호출
            response = client.chat.completions.create(
                model=model_name,
                messages=[
                    {'role': 'system', 'content': system_prompt},
                    {'role': 'user', 'content': user_prompt}
                ],
                temperature=0.7,
                max_tokens=1024,
            )

            # 응답 추출
            generated_text = response.choices[0].message.content.strip()

            logger.info(f"Generated {len(generated_text)} characters using Groq")
            logger.debug(f"Response preview: {generated_text[:200]}...")

            return generated_text

        except Exception as e:
            logger.error(f"Groq generation failed: {e}")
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

            # ```yaml ... ``` 블록이 있으면 추출 (닫는 ``` 없어도 처리)
            if '```yaml' in content:
                remaining = content.split('```yaml', 1)[1].lstrip('\n')
                content = remaining.split('```', 1)[0].strip()
                logger.debug("Extracted YAML from markdown block")

            # ```json ... ``` 블록이 있으면 추출
            elif '```json' in content:
                remaining = content.split('```json', 1)[1].lstrip('\n')
                content = remaining.split('```', 1)[0].strip()
                logger.debug("Extracted JSON from markdown block")

            # ``` ... ``` 블록이 있으면 추출 (언어 지정 없는 경우)
            elif content.startswith('```'):
                remaining = content.split('```', 1)[1].lstrip('\n')
                content = remaining.split('```', 1)[0].strip()
                logger.debug("Extracted content from generic code block")

            # LLM 출력 전처리: Python 스타일 문자열 이어쓰기 수정
            # "string1" \n "string2"  → "string1 string2"
            # "string1" + "string2"  → "string1 string2"
            content = re.sub(r'"\s*(?:\n|\+)\s*"', ' ', content)

            # LLM 출력 전처리: 콜론 포함 YAML 값 자동 인용
            # e.g.  value: Urgent: Review  →  value: "Urgent: Review"
            content = re.sub(
                r'^(\s*[\w-]+:\s+)([^\'"|\->\[{][^\n]*)$',
                lambda m: m.group(0) if ': ' not in m.group(2)
                          else '{}"{}"\n'.format(
                              m.group(1),
                              m.group(2).rstrip('\n').replace('"', '\\"')
                          ).rstrip('\n'),
                content,
                flags=re.MULTILINE
            )

            # YAML 파싱 (JSON도 파싱 가능)
            data = yaml.safe_load(content)

            if isinstance(data, list):
                # LLM이 steps 배열을 직접 반환한 경우 래핑
                logger.warning("LLM returned a list instead of dict, wrapping as steps")
                data = {
                    'scenario_name': 'Generated Scenario',
                    'description': 'LLM-generated attack scenario',
                    'steps': data
                }
            elif not isinstance(data, dict):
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

                params = step_dict.get('parameters', {})
                # LLM이 [{key: k, value: v}, ...] 형식으로 반환하는 경우 dict로 변환
                if isinstance(params, list):
                    params = {
                        item.get('key', str(i)): item.get('value', '')
                        for i, item in enumerate(params)
                        if isinstance(item, dict)
                    }

                step = AttackStep(
                    description=step_dict.get('description', 'No description'),
                    technique=step_dict.get('technique', 'T0000 - Unknown'),
                    parameters=params,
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
        except GenerationError:
            raise  # 내부 GenerationError는 그대로 전파
        except Exception as e:
            logger.error(f"Response parsing failed: {e}")
            logger.error(f"Response (first 500 chars): {response[:500]}")
            logger.error(f"Extracted content (first 500 chars): {content[:500]}")
            raise GenerationError(f"Parsing failed: {e}")

    def generate_scenario(
        self,
        objective: str,
        ttps: List[TTP],
        num_steps: int = 5,
        platform: Optional[str] = None,
    ) -> Scenario:
        """
        주어진 목표와 TTP 목록으로 시나리오 생성

        Args:
            objective: 공격 목표 (예: "ransomware attack", "data exfiltration")
            ttps: 사용 가능한 TTP 목록
            num_steps: 시나리오 단계 수
            platform: 대상 플랫폼 (예: 'Linux', 'Windows'). 지정 시 해당 플랫폼 TTP만 사용

        Returns:
            생성된 Scenario 객체

        Raises:
            GenerationError: LLM 생성 실패 시
        """
        if not ttps:
            logger.error("No TTPs provided for scenario generation")
            raise GenerationError("No TTPs provided for scenario generation")

        if num_steps <= 0:
            logger.error(f"Invalid num_steps: {num_steps}")
            raise GenerationError("num_steps must be greater than 0")

        logger.info(f"Generating scenario: objective='{objective}', platform={platform}, num_steps={num_steps}, ttps_count={len(ttps)}")

        prompt = self._build_prompt(objective, ttps, num_steps, platform)
        response = self._generate_with_llm(prompt)
        return self._parse_llm_response(response)

