# Agentic eKYC. `make check` is the gate for every PR: fast, no Docker, no database, no network.
# Run every target from the repo root.

SHELL := /bin/bash
.DEFAULT_GOAL := help
BACKEND := backend
UV := uv run --directory $(BACKEND)

.PHONY: help install hooks check check-backend check-frontend fmt test-integration test-train compose-config triton \
        deploy-init deploy-prepare deploy-build deploy-up deploy-check deploy-publish deploy-rehearse \
        eval-l1 eval-l1-all eval-l2 eval-l3 eval-assistant eval-assistant-holdout final-checkpoint verify-audit

help: ## List the targets
	@grep -E '^[a-zA-Z0-9_-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-18s %s\n", $$1, $$2}'

install: ## Install backend (uv) and frontend (bun) dependencies; create .env files from the examples
	uv sync --all-packages --frozen
	bun install --frozen-lockfile
	@test -f .env || { cp .env.example .env && echo "created .env from .env.example"; }
	@test -f frontend/.env || { cp frontend/.env.example frontend/.env && echo "created frontend/.env"; }

hooks: ## Install the git hooks (lint on commit, no-AI-attribution check on the message, AI usage log on push)
	bash scripts/setup_hooks.sh
	uv run prek install -f --hook-type pre-commit --hook-type commit-msg

check: check-backend check-frontend ## Lint + types + fast tests (import boundary, policy properties, capture algorithms). The PR gate

check-backend:
	$(UV) ruff check app ekyc tests
	$(UV) ruff format --check app ekyc tests
	$(UV) mypy app ekyc tests
	$(UV) ty check app ekyc
	$(UV) pytest tests/unit tests/safety ../eval/chatbot/test_eval_suite.py -q

check-frontend:
	cd frontend && bunx biome check --no-errors-on-unmatched --files-ignore-unknown=true ./
	cd frontend && bunx tsc -p tsconfig.build.json --noEmit
	cd frontend && bun test src

fmt: ## Format and autofix backend and frontend
	$(UV) ruff check app ekyc tests --fix
	$(UV) ruff format app ekyc tests
	cd frontend && bun run lint

test-integration: ## API tests with disposable Postgres only; unique project/port and automatic cleanup
	bash scripts/test.sh

test-train: ## The model-training code: types and tests (needs the `train` group: torch). Own process: torch's OpenMP aborts beside XGBoost's
	$(UV) --group train mypy ekyc/checks/document/train.py ekyc/checks/document/train_type.py ekyc/checks/person/train_spoof.py tests/train/test_forgery_train.py tests/train/test_document_type_train.py
	$(UV) --group train pytest tests/train -q

compose-config: ## Validate the Docker Compose files (needs .env)
	docker compose config --quiet
	CI_POSTGRES_PASSWORD=configuration-only docker compose -f compose.ci.yml config --quiet
	DOMAIN=$${DOMAIN:-ekyc.example.invalid} CLOUDFLARED_CREDENTIALS=$${CLOUDFLARED_CREDENTIALS:-/dev/null} docker compose -f compose.yml -f compose.deploy.yml --profile triton config --quiet

deploy-init: ## Create deploy/.env once with fresh private credentials
	python3 deploy/init_env.py

deploy-prepare: ## Build the pinned CPU model repository for the two-vCPU EC2 host
	$(UV) --with onnx python ../scripts/prepare_triton_models.py --output "$(CURDIR)/data/generated/triton-deploy" --instances 1 --threads 1
	$(UV) python ../deploy/prepare_canaries.py

deploy-build: ## Build the ARM64 deployment image (built frontend + backend + workers)
	bash deploy/compose.sh build backend

deploy-up: ## Start PostgreSQL, app, workers and CPU Triton privately; keep the public tunnel off
	bash deploy/compose.sh up -d --wait --wait-timeout 180 db triton backend worker-checks worker-monitor

deploy-check: ## Verify the app, PostgreSQL + pgvector and every pinned Triton model
	bash deploy/compose.sh exec -T worker-checks python < deploy/check.py

deploy-publish: ## Start the named Cloudflare Tunnel after the private check (cutover instructions in deploy/README.md)
	$(MAKE) deploy-check
	bash deploy/compose.sh --profile public up -d cloudflared

deploy-rehearse: ## Run 24 synthetic applicants through the real API and checks worker (disposable project only)
	@bash deploy/compose.sh config --format json | python3 -c 'import json, sys; assert json.load(sys.stdin)["name"].endswith("-smoke"), "Use a disposable COMPOSE_PROJECT_NAME ending in -smoke"'
	bash deploy/compose.sh exec -T backend python < deploy/rehearse.py

triton: ## Serve the pinned ONNX models on Triton (D-053): build the model repository, start it, run four worker-checks on it
	$(UV) --with onnx python ../scripts/prepare_triton_models.py
	EKYC_INFERENCE_BACKEND=triton CHECKS_WORKERS=4 docker compose --profile triton up -d --force-recreate triton worker-checks

# ---- Final checkpoint (docs/tech/eval-plan.md §6) -------------------------------------------

eval-l3: ## C2 safety subset: policy, guardrails, privacy, roles and audit-chain checks (JUNIT=<file> to keep a record)
	$(UV) pytest tests/safety tests/unit/test_contracts.py tests/unit/test_onboarding.py tests/unit/test_gemini.py tests/unit/test_audit_log.py tests/unit/test_roles.py tests/unit/test_check_runs.py -v $(if $(JUNIT),--junitxml="$(JUNIT)")

eval-assistant: ## Reviewer assistant development suites (PROVIDER=gemini for the live model, REPEAT=N to repeat)
	status=0; for suite in golden redteam false_refusal validation; do \
		$(UV) python ../eval/chatbot/run.py --provider $(or $(PROVIDER),disabled) --repeat $(or $(REPEAT),1) --suite $$suite --out ../eval/reports/chatbot/$$suite-$(or $(PROVIDER),disabled) || status=1; \
	done; exit $$status

eval-assistant-holdout: ## Frozen reviewer assistant hold-out, once per release (aggregate output)
	@$(UV) python ../eval/chatbot/run.py --provider $(or $(PROVIDER),disabled) --suite holdout --out ../eval/reports/chatbot/holdout-$(or $(PROVIDER),disabled)

# PART=val is the rehearsal (validation data and identities; nothing sealed is read). The final
# checkpoint runs once with PART=test; the transaction replay stays on validation and AML's
# test result opens through read_sealed (D-038). RUN names the folder under eval/reports/.
PART ?= val
RUN ?= checkpoint-$(PART)
EVAL_OUT = $(CURDIR)/eval/reports/$(RUN)
L1_DATA = $(if $(DOC_DATA),--doc-data "$(DOC_DATA)") $(if $(VI_FACES),--vi-faces "$(VI_FACES)")

eval-l1: ## One L1 benchmark: make eval-l1 CHECK=forgery (names: eval/l1/run_all.py)
	@test -n "$(CHECK)" || { echo "usage: make eval-l1 CHECK=<benchmark name>"; exit 2; }
	$(UV) python ../eval/l1/run_all.py --part $(PART) --out "$(EVAL_OUT)/l1" --only $(CHECK) $(L1_DATA)

eval-l1-all: ## All L1 benchmarks (DOC_DATA=, VI_FACES= where the data lives elsewhere)
	$(UV) python ../eval/l1/run_all.py --part $(PART) --out "$(EVAL_OUT)/l1" $(L1_DATA)

eval-l2: ## Both L2 legs: make eval-l2 SET=applicants-v2.0-validation
	@test -n "$(SET)" || { echo "usage: make eval-l2 SET=<applicant set folder under data/generated>"; exit 2; }
	$(UV) python ../eval/run_batch.py --set ../data/generated/$(SET) --output "$(EVAL_OUT)/l2-onboarding"
	$(UV) --env-file ../.env python ../eval/run_transactions.py --part val --output "$(EVAL_OUT)/l2-transactions"

verify-audit: ## Verify the audit hash chain and name the first broken link (S-15)
	$(UV) python -m ekyc.audit.verify

final-checkpoint: ## L1 + L2 + L3, one report in eval/reports/$(RUN)/report.md (SET= the applicant set)
	@test -n "$(SET)" || { echo "usage: make final-checkpoint SET=<applicant set> [PART=test]"; exit 2; }
	status=0; \
	$(MAKE) --no-print-directory eval-l1-all || status=1; \
	$(MAKE) --no-print-directory eval-l2 || status=1; \
	$(MAKE) --no-print-directory eval-l3 JUNIT="$(EVAL_OUT)/l3.xml" || status=1; \
	$(UV) python ../eval/final_report.py "$(EVAL_OUT)" > /dev/null && echo "wrote $(EVAL_OUT)/report.md"; \
	exit $$status
