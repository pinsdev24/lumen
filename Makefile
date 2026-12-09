.DEFAULT_GOAL := help
COMPOSE := docker compose

help: ## List the available commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'

up: ## Build and start the whole stack (web on :3000, API on :8000)
	$(COMPOSE) up -d --build
	@echo "Lumen is starting: http://localhost:3000 (GraphQL playground: http://localhost:8000/graphql)"

up-gpu: ## Same as up, with an NVIDIA GPU for Ollama
	$(COMPOSE) -f docker-compose.yml -f docker-compose.gpu.yml up -d --build

up-observability: ## Start the stack plus Jaeger on :16686, with question traces on
	OTEL_EXPORTER_OTLP_ENDPOINT=http://jaeger:4318 $(COMPOSE) --profile observability up -d --build
	@echo "Traces: http://localhost:16686 (service lumen-worker)"

models: ## Pull the default local models into Ollama (a few GB, once)
	$(COMPOSE) --profile models run --rm ollama-models

down: ## Stop the stack (data is kept)
	$(COMPOSE) down

reset: ## Stop the stack and delete all data volumes
	$(COMPOSE) down -v

logs: ## Follow logs of the API and worker
	$(COMPOSE) logs -f api worker

migrate: ## Apply database migrations
	$(COMPOSE) run --rm migrate

test: ## Run backend tests and frontend checks
	cd backend && uv run pytest
	cd frontend && npm run typecheck && npm run lint && npm test

lint: ## Lint and type-check everything
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests
	cd frontend && npm run lint && npm run typecheck

EVAL_SET ?= evals/sets/saltmarsh.yaml
EVAL_ARGS ?=

eval: ## Score every strategy on the sample eval set (after make up and make models)
	$(COMPOSE) run --rm -v ./samples:/samples:ro -v ./backend/evals:/app/evals worker \
		python -m app.evals.run $(EVAL_SET) $(EVAL_ARGS)

eval-gate: ## Retrieval-only quality gate, as CI runs it (CPU embeddings, no Ollama)
	cd backend && EMBED_PROVIDER=fastembed RERANKER_MODEL= GRAPH_ENABLED=false \
		uv run python -m app.evals.run $(EVAL_SET) --strategies vector --retrieval-only \
		--chunks structure --check evals/thresholds.yaml --out evals/results/ci

schema: ## Export the GraphQL schema and regenerate frontend types
	cd backend && uv run python -m app.api.graphql.export ../schema.graphql
	cd frontend && npm run codegen

.PHONY: help up up-gpu up-observability models down reset logs migrate test lint eval eval-gate schema
