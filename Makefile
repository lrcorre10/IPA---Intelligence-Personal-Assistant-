# IPA — developer tasks
.DEFAULT_GOAL := help
.PHONY: help up down logs build test lint fmt typecheck eval install hooks

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

up: ## Start the full stack (app + collector + jaeger)
	docker compose up --build

down: ## Stop the stack and remove containers
	docker compose down

logs: ## Tail app logs
	docker compose logs -f app

build: ## Build the app image
	docker compose build

install: ## Install the package with dev extras (uv if available, else python -m pip)
	@if command -v uv >/dev/null 2>&1; then \
		echo "Using uv…"; uv pip install -e ".[dev]"; \
	else \
		python3 -m pip install -e ".[dev]"; \
	fi

hooks: ## Install pre-commit hooks
	pre-commit install

test: ## Run the test suite
	pytest

lint: ## Lint with ruff
	ruff check .

fmt: ## Format with ruff
	ruff format .
	ruff check --fix .

typecheck: ## Type-check with mypy
	mypy

eval: ## Run the guardrail evaluation harness
	python evals/run_eval.py
