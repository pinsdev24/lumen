.DEFAULT_GOAL := help
COMPOSE := docker compose

# Where Ollama runs. "docker" (default) uses the ollama service in the compose stack.
# "host" uses Ollama installed on this machine, which on a Mac gets the Apple GPU (Docker
# can't): containers reach it at host.docker.internal and the ollama service is not
# started. Set it per command (make up LUMEN_OLLAMA=host) or once in your shell profile
# (export LUMEN_OLLAMA=host).
LUMEN_OLLAMA ?= docker
# Address of the host's Ollama on this machine and as seen from the containers.
OLLAMA_HOST_URL ?= http://localhost:11434
OLLAMA_CONTAINER_URL ?= http://host.docker.internal:11434
# Model names: the values in .env if set there, otherwise the defaults.
env_value = $(or $(shell sed -n 's/^$(1)=//p' .env 2>/dev/null | tail -n 1),$(2))
OLLAMA_CHAT_MODEL ?= $(call env_value,OLLAMA_CHAT_MODEL,qwen3:4b)
OLLAMA_EMBED_MODEL ?= $(call env_value,OLLAMA_EMBED_MODEL,nomic-embed-text)

ifeq ($(LUMEN_OLLAMA),host)
  # docker-compose.yml passes this to the backend containers as OLLAMA_BASE_URL.
  export LUMEN_OLLAMA_URL := $(OLLAMA_CONTAINER_URL)
  # Name the services to start, so compose leaves the ollama service out entirely:
  # --scale ollama=0 still pulled its 2.5 GB image.
  UP_SERVICES := api worker web
  OBSERVABILITY_SERVICES := jaeger
  CHECK_OLLAMA := check-ollama
else ifneq ($(LUMEN_OLLAMA),docker)
  $(error LUMEN_OLLAMA must be "docker" or "host", not "$(LUMEN_OLLAMA)")
endif

help: ## List the available commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'

up: $(CHECK_OLLAMA) ## Build and start the whole stack (web on :3000, API on :8000)
	$(COMPOSE) up -d --build $(UP_SERVICES)
	@echo "Lumen is starting: http://localhost:3000 (GraphQL playground: http://localhost:8000/graphql)"

up-gpu: ## Same as up, with an NVIDIA GPU for Ollama
	$(COMPOSE) -f docker-compose.yml -f docker-compose.gpu.yml up -d --build

up-observability: $(CHECK_OLLAMA) ## Start the stack plus Jaeger on :16686, with question traces on
	OTEL_EXPORTER_OTLP_ENDPOINT=http://jaeger:4318 $(COMPOSE) --profile observability up -d --build $(UP_SERVICES) $(OBSERVABILITY_SERVICES)
	@echo "Traces: http://localhost:16686 (service lumen-worker)"

models: $(CHECK_OLLAMA) ## Pull the local models into Ollama (a few GB, once)
ifeq ($(LUMEN_OLLAMA),host)
	ollama pull $(OLLAMA_EMBED_MODEL)
	ollama pull $(OLLAMA_CHAT_MODEL)
else
	OLLAMA_EMBED_MODEL=$(OLLAMA_EMBED_MODEL) OLLAMA_CHAT_MODEL=$(OLLAMA_CHAT_MODEL) \
		$(COMPOSE) --profile models run --rm ollama-models
endif

check-ollama: ## Check that Ollama on this machine is running (LUMEN_OLLAMA=host)
	@command -v ollama >/dev/null || { echo "ollama is not installed: https://ollama.com/download"; exit 1; }
	@curl -sf $(OLLAMA_HOST_URL)/api/version >/dev/null || { \
		echo "Ollama is not answering on $(OLLAMA_HOST_URL). Start it (open the Ollama app, or run: ollama serve)."; \
		exit 1; }
	@echo "Ollama on this machine: $$(curl -s $(OLLAMA_HOST_URL)/api/version)"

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

eval: $(CHECK_OLLAMA) ## Score every strategy on the sample eval set (after make up and make models)
	$(COMPOSE) run --rm -v ./samples:/samples:ro -v ./backend/evals:/app/evals worker \
		python -m app.evals.run $(EVAL_SET) $(EVAL_ARGS)

EVAL_BASELINE ?= evals/results/saltmarsh.json

eval-auto: $(CHECK_OLLAMA) ## Re-run only Auto (about 1/5 of make eval), compared with the last full run
	$(COMPOSE) run --rm -v ./samples:/samples:ro -v ./backend/evals:/app/evals worker \
		python -m app.evals.run $(EVAL_SET) --strategies auto --baseline $(EVAL_BASELINE) $(EVAL_ARGS)

eval-router: $(CHECK_OLLAMA) ## Route the eval questions only (a minute or two); scores projected from the last full run
	$(COMPOSE) run --rm -v ./samples:/samples:ro -v ./backend/evals:/app/evals worker \
		python -m app.evals.run $(EVAL_SET) --router-only --baseline $(EVAL_BASELINE) $(EVAL_ARGS)

eval-gate: ## Retrieval-only quality gate, as CI runs it (CPU embeddings, no Ollama)
	cd backend && EMBED_PROVIDER=fastembed RERANKER_MODEL= GRAPH_ENABLED=false \
		uv run python -m app.evals.run $(EVAL_SET) --strategies vector --retrieval-only \
		--chunks structure --check evals/thresholds.yaml --out evals/results/ci

DEMO_PLAN ?= samples/demo.yaml
DEMO_ARGS ?=

demo-snapshot: $(CHECK_OLLAMA) ## Record the static demo into frontend/public/demo (after make up and make models; about an hour)
	@curl -sf http://localhost:8000/healthz >/dev/null || { echo "Start the stack first: make up"; exit 1; }
	$(COMPOSE) run --rm -v ./samples:/samples:ro -v ./frontend/src/graphql/generated:/operations:ro \
		-v ./frontend/public/demo:/out worker \
		python -m app.demo.snapshot /$(DEMO_PLAN) --operations /operations/gql.ts --out /out \
		--api http://api:8000 $(DEMO_ARGS)

demo-preview: ## Build the static demo and serve it at http://localhost:4000/lumen/
	@command -v npm >/dev/null || { echo "The preview builds on this machine: install Node.js 20.9 or later first."; exit 1; }
	cd frontend && { [ -d node_modules ] || npm ci; } && npm run build:demo
	mkdir -p .demo-site && ln -sfn ../frontend/out .demo-site/lumen
	@echo "Static demo: http://localhost:4000/lumen/"
	python3 -m http.server 4000 --directory .demo-site

schema: ## Export the GraphQL schema and regenerate frontend types
	cd backend && uv run python -m app.api.graphql.export ../schema.graphql
	cd frontend && npm run codegen

.PHONY: help up up-gpu up-observability models check-ollama down reset logs migrate test lint eval eval-auto eval-router eval-gate demo-snapshot demo-preview schema
