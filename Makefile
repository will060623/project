# ============================================================================
# attack-simulator 팀 공용 Makefile
# ============================================================================
# 사용법: make <명령어>
# 전체 명령어 목록: make help
# ============================================================================

.DEFAULT_GOAL := help
SHELL := /bin/bash

# ── 색상 ──
CYAN  := \033[36m
GREEN := \033[32m
RESET := \033[0m

# ── 환경 변수 ──
PYTHON      := python3
PIP         := pip3
DOCKER_COMP := docker compose

# ============================================================================
# 초기 설정
# ============================================================================

.PHONY: setup
setup: ## 프로젝트 초기 설정 (최초 1회 실행)
	@echo "$(CYAN)>>> Python 의존성 설치$(RESET)"
	$(PIP) install ruff pre-commit pytest pytest-asyncio pytest-cov
	$(PIP) install -r execution-service/requirements.txt
	$(PIP) install -r core-service/requirements.txt
	$(PIP) install -r dashboard/requirements.txt
	@echo "$(CYAN)>>> pre-commit 훅 설치$(RESET)"
	pre-commit install
	@echo "$(GREEN)>>> 초기 설정 완료!$(RESET)"

.PHONY: setup-core
setup-core: ## Core Service만 설치 (A, B 팀원용)
	$(PIP) install ruff pre-commit pytest pytest-cov
	$(PIP) install -r core-service/requirements.txt
	pre-commit install

.PHONY: setup-exec
setup-exec: ## Execution Service만 설치 (C 팀원용)
	$(PIP) install ruff pre-commit pytest pytest-asyncio pytest-cov
	$(PIP) install -r execution-service/requirements.txt
	pre-commit install

# ============================================================================
# 코드 품질
# ============================================================================

.PHONY: lint
lint: ## 전체 코드 린트 검사
	ruff check .

.PHONY: format
format: ## 전체 코드 포매팅 (자동 수정)
	ruff format .
	ruff check --fix .

.PHONY: format-check
format-check: ## 포매팅 검사만 (수정하지 않음)
	ruff format --check .

# ============================================================================
# 테스트
# ============================================================================

.PHONY: test
test: ## 전체 테스트 실행
	$(PYTHON) -m pytest

.PHONY: test-core
test-core: ## Core Service 테스트만
	$(PYTHON) -m pytest core-service/tests/ -v

.PHONY: test-exec
test-exec: ## Execution Service 테스트만
	$(PYTHON) -m pytest execution-service/tests/ -v

.PHONY: test-unit
test-unit: ## 유닛 테스트만
	$(PYTHON) -m pytest core-service/tests/unit/ execution-service/tests/unit/ -v

.PHONY: test-cov
test-cov: ## 커버리지 포함 테스트
	$(PYTHON) -m pytest --cov=core-service/src --cov=execution-service/src --cov-report=term-missing

# ============================================================================
# Docker (Execution Service 공격 환경)
# ============================================================================

.PHONY: docker-build
docker-build: ## 공격 환경 Docker 이미지 빌드
	cd execution-service/docker && $(DOCKER_COMP) build

.PHONY: docker-up
docker-up: ## 공격 환경 Docker 컨테이너 시작
	cd execution-service/docker && $(DOCKER_COMP) up -d

.PHONY: docker-down
docker-down: ## 공격 환경 Docker 컨테이너 중지
	cd execution-service/docker && $(DOCKER_COMP) down

.PHONY: docker-test
docker-test: ## Docker 환경 검증 스크립트 실행
	cd execution-service/docker && bash test_environment.sh

.PHONY: docker-logs
docker-logs: ## Docker 컨테이너 로그 확인
	cd execution-service/docker && $(DOCKER_COMP) logs -f

# ============================================================================
# 서비스 실행
# ============================================================================

.PHONY: run-exec
run-exec: ## Execution Service 실행 (포트 5001)
	cd execution-service && uvicorn src.api.server:app --host 0.0.0.0 --port 5001 --reload

.PHONY: run-core
run-core: ## Core Service 실행 (포트 5000) — TODO: Core 팀이 구현
	@echo "Core Service 실행 명령어를 여기에 추가해주세요"
	@echo "예: cd core-service && flask run --port 5000"

.PHONY: run-dashboard
run-dashboard: ## Dashboard 실행 (포트 8080) — TODO: 공동 구현
	@echo "Dashboard 실행 명령어를 여기에 추가해주세요"

# ============================================================================
# Git
# ============================================================================

.PHONY: check
check: format-check lint test-unit ## CI 파이프라인 — 포매팅 + 린트 + 유닛 테스트
	@echo "$(GREEN)>>> 전체 검사 통과!$(RESET)"

# ============================================================================
# 도움말
# ============================================================================

.PHONY: help
help: ## 사용 가능한 명령어 목록
	@echo ""
	@echo "$(CYAN)attack-simulator 팀 공용 명령어$(RESET)"
	@echo "================================"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  $(GREEN)%-18s$(RESET) %s\n", $$1, $$2}'
	@echo ""
