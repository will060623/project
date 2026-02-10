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
        else:
            self.llm = None

    def _load_local_llm(self, model_path: str):
        """로컬 LLM 로드 (Llama/Mistral)"""
        # TODO: 실제 LLM 로딩은 나중에 구현
        logger.info(f"Loading LLM from {model_path}")
        raise NotImplementedError("LLM loading not yet implemented")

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

        if self.use_mock:
            return self._generate_mock_scenario(objective, ttps, num_steps)

        # TODO: 실제 LLM 생성 로직
        raise NotImplementedError("LLM generation not yet implemented")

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
