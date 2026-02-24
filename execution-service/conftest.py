"""pytest 설정 — 통합 테스트용 Docker 환경 fixture 포함."""

import sys
from pathlib import Path

import pytest

# 프로젝트 경로 설정
PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT.parent))


@pytest.fixture(scope="session")
def docker_env():
    """Docker 환경을 세션 단위로 시작/정리한다.

    통합 테스트에서만 사용. 세션 시작 시 docker-compose up,
    세션 종료 시 docker-compose down -v.
    """
    from docker_executor.docker_executor import DockerExecutor

    executor = DockerExecutor()
    executor.start_environment()
    yield executor
    executor.stop_environment()


@pytest.fixture(scope="session")
def orchestrator(docker_env):
    """Docker 환경이 준비된 상태의 Orchestrator를 반환한다."""
    from orchestrator.execution_orchestrator import ExecutionOrchestrator

    orch = ExecutionOrchestrator()
    return orch
