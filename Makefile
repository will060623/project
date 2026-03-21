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
PRE_COMMIT_HOME := $(CURDIR)/.cache/pre-commit

# ============================================================================
# 초기 설정
# ============================================================================

.PHONY: setup
setup: ## 프로젝트 초기 설정 (최초 1회 실행)
	@echo "$(CYAN)>>> Python 의존성 설치$(RESET)"
	$(PIP) install -r requirements-dev.txt
	$(PIP) install -r execution-service/requirements.txt
	$(PIP) install -r core-service/requirements.txt
	$(PIP) install -r dashboard/requirements.txt
	@echo "$(CYAN)>>> pre-commit 훅 설치$(RESET)"
	PRE_COMMIT_HOME=$(PRE_COMMIT_HOME) pre-commit install
	@echo "$(GREEN)>>> 초기 설정 완료!$(RESET)"

.PHONY: setup-core
setup-core: ## Core Service만 설치 (A, B 팀원용)
	$(PIP) install -r requirements-dev.txt
	$(PIP) install -r core-service/requirements.txt
	PRE_COMMIT_HOME=$(PRE_COMMIT_HOME) pre-commit install

.PHONY: setup-exec
setup-exec: ## Execution Service만 설치 (C 팀원용)
	$(PIP) install -r requirements-dev.txt
	$(PIP) install -r execution-service/requirements.txt
	PRE_COMMIT_HOME=$(PRE_COMMIT_HOME) pre-commit install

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
test-exec: ## Execution Service 유닛 테스트(안정 기본: TestClient 파일 제외)
	cd execution-service && timeout 180s $(PYTHON) -m pytest tests/unit/ -v --ignore=tests/unit/test_api_server.py

.PHONY: test-exec-api
test-exec-api: ## Execution Service API 유닛 테스트(간헐 hang, 필요 시 수동 실행)
	cd execution-service && timeout 120s $(PYTHON) -m pytest tests/unit/test_api_server.py -v -n 1 -o timeout=120

.PHONY: test-exec-integration
test-exec-integration: ## Execution Service 통합 테스트(Docker 필요)
	cd execution-service && $(PYTHON) -m pytest tests/integration/ -v

.PHONY: test-unit
test-unit: ## 유닛 테스트만
	$(MAKE) test-core
	$(MAKE) test-exec

.PHONY: test-unit-fast
test-unit-fast: ## 유닛 테스트 병렬 실행 (xdist)
	cd core-service && $(PYTHON) -m pytest tests/unit/ -v -n auto --dist worksteal
	cd execution-service && $(PYTHON) -m pytest tests/unit/ -v -n auto --dist worksteal --ignore=tests/unit/test_api_server.py

.PHONY: test-dash
test-dash: ## Dashboard 테스트만
	cd dashboard && $(PYTHON) -m pytest tests/ -v

.PHONY: test-e2e-script
test-e2e-script: ## E2E 스모크 스크립트 단위 테스트
	$(PYTHON) -m pytest execution-service/tests/unit/test_e2e_script.py -v

.PHONY: test-rerun
test-rerun: ## 실패 테스트 1회 자동 재시도 (rerunfailures)
	$(PYTHON) -m pytest -o addopts="-v --tb=short -p rerunfailures" --reruns 1 --reruns-delay 1

.PHONY: test-cov
test-cov: ## 커버리지 포함 테스트
	$(PYTHON) -m pytest --cov=core-service/src --cov=execution-service/src --cov-report=term-missing

.PHONY: typecheck
typecheck: ## 정적 타입 검사 (mypy + pyright)
	mypy --config-file pyproject.toml
	pyright

.PHONY: secrets-scan
secrets-scan: ## 시크릿 탐지 (detect-secrets pre-commit hook)
	PRE_COMMIT_HOME=$(PRE_COMMIT_HOME) pre-commit run detect-secrets --all-files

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
	cd execution-service && $(PYTHON) -m uvicorn src.api.server:app --host 0.0.0.0 --port 5001 --reload

.PHONY: run-exec-host
run-exec-host: ## Gateway/backend 연동용 Execution Service 실행 (호스트 포트 5002)
	cd execution-service && $(PYTHON) -m uvicorn src.api.server:app --host 0.0.0.0 --port 5002 --reload

.PHONY: openapi-exec
openapi-exec: ## Execution Service OpenAPI JSON 내보내기
	cd execution-service && $(PYTHON) scripts/export_openapi.py

.PHONY: vm-readiness
vm-readiness: ## Week 7 VM 준비 상태 점검
	cd execution-service && bash scripts/check_vm_week7_readiness.sh

.PHONY: vm-evidence
vm-evidence: ## Week 7 VM 실환경 증적 수집 (boot/ssh/insmod)
	cd execution-service && bash scripts/collect_vm_week7_evidence.sh

.PHONY: vm-playbook-evidence
vm-playbook-evidence: ## Week 7 VM 전용 Playbook(T1014) 실행 증적 수집
	cd execution-service && bash scripts/collect_t1014_playbook_evidence.sh

.PHONY: vm-live-safe
vm-live-safe: ## VS Code/WSL 안전 모드로 VM live validation 실행
	cd execution-service && $(PYTHON) scripts/run_vm_live_validation.py

.PHONY: juice-shop-live-safe
juice-shop-live-safe: ## Juice Shop 관리자 API+UI live validation 실행
	cd execution-service && $(PYTHON) scripts/run_juice_shop_live_validation.py

.PHONY: ransomware-live-safe
ransomware-live-safe: ## Demo 3 랜섬웨어 live validation 실행
	cd execution-service && $(PYTHON) scripts/run_ransomware_live_validation.py $(if $(DASHBOARD_BASE),--dashboard-base $(DASHBOARD_BASE),)

.PHONY: phase5-gate
phase5-gate: ## Phase 5 공식 게이트 실행 (E2E + Core + Juice Shop + VM + Ransomware)
	$(PYTHON) scripts/run_phase5_gate.py

.PHONY: run-core
run-core: ## Core Service 실행 (포트 5000)
	cd core-service && CORE_APP_API_BASE=http://127.0.0.1:8000 $(PYTHON) -m flask --app src.api.server:app run --host 0.0.0.0 --port 5000

.PHONY: run-app
run-app: ## App 통합 FastAPI 실행 (포트 8000)
	cd app && $(PYTHON) -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload

.PHONY: openapi-app
openapi-app: ## App FastAPI OpenAPI JSON 내보내기
	cd app && $(PYTHON) scripts/export_openapi.py

.PHONY: db-bootstrap
db-bootstrap: ## App용 PostgreSQL 컨테이너 기동 + 스키마 초기화
	bash app/scripts/postgres_bootstrap.sh

.PHONY: db-bootstrap-seed
db-bootstrap-seed: ## App용 PostgreSQL 기동 + 스키마 + MITRE technique 시드
	bash app/scripts/postgres_bootstrap.sh --seed-mitre

.PHONY: db-seed-mitre
db-seed-mitre: ## mitre_techniques 시드만 재적재
	$(PYTHON) app/scripts/seed_mitre_techniques.py

.PHONY: run-dashboard
run-dashboard: ## Dashboard 실행 (포트 8080)
	cd dashboard && $(PYTHON) -m flask --app app run --host 0.0.0.0 --port 8080

.PHONY: e2e-smoke
e2e-smoke: ## Execution Service -> Dashboard E2E 스모크 테스트
	bash scripts/e2e_test.sh

# ============================================================================
# Git
# ============================================================================

.PHONY: check
check: format-check lint test-unit test-dash ## CI 파이프라인 — 포매팅 + 린트 + 유닛 테스트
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
