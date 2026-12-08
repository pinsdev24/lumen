.DEFAULT_GOAL := help
COMPOSE := docker compose

help: ## List the available commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'

up: ## Build and start the whole stack (web on :3000, API on :8000)
	$(COMPOSE) up -d --build
	@echo "Lumen is starting: http://localhost:3000 (GraphQL playground: http://localhost:8000/graphql)"

up-gpu: ## Same as up, with an NVIDIA GPU for Ollama
	$(COMPOSE) -f docker-compose.yml -f docker-compose.gpu.yml up -d --build

up-observability: ## Start the stack plus Jaeger on :16686
	$(COMPOSE) --profile observability up -d --build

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

schema: ## Export the GraphQL schema and regenerate frontend types
	cd backend && uv run python -m app.api.graphql.export ../schema.graphql
	cd frontend && npm run codegen

.PHONY: help up up-gpu up-observability models down reset logs migrate test lint schema
