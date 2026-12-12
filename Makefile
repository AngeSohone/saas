SERVICES := account catalog inventory marketing sales
COMPOSE  ?= podman compose
UV       ?= uv

.DEFAULT_GOAL := help
.PHONY: help install test test-integration cov lint fmt typecheck check dev-token up down logs \
        $(addprefix run-,$(SERVICES)) $(addprefix worker-,$(SERVICES)) $(addprefix migrate-,$(SERVICES)) \
        $(addprefix image-,$(SERVICES)) import-samples keycloak-sync \
        js-install api-types js-test web web-build mobile

help: ## List targets
	@grep -hE '^[a-zA-Z_%-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'

install: ## Create .venv with every package and dev tool
	$(UV) sync --all-packages

test: ## Unit + API tests (no containers)
	$(UV) run pytest -q

test-integration: ## PostgreSQL / RabbitMQ tests (needs a running Podman machine)
	$(UV) run pytest -q -m integration

cov: ## Tests with coverage report
	$(UV) run pytest -q --cov=libs/python --cov=services --cov-report=term-missing:skip-covered

lint: ## Ruff + architecture contracts
	$(UV) run ruff check libs services samples
	$(UV) run ruff format --check libs services samples
	$(UV) run lint-imports

fmt: ## Format and auto-fix
	$(UV) run ruff format libs services samples
	$(UV) run ruff check --fix libs services samples

typecheck: ## mypy
	$(UV) run mypy libs/python/*/src services/*/src

check: lint test ## What CI runs first

dev-token: ## Local JWT without Keycloak (writes .dev/jwt.env); SHOP=<uuid> ROLE=owner|vendor
	$(UV) run python -m gnango_testing.devtoken $(if $(SHOP),--shop $(SHOP)) $(if $(ROLE),--role $(ROLE))

up: ## Start postgres, rabbitmq, redis and all services (ports 8001-8005)
	@test -f .dev/jwt.env || $(MAKE) -s dev-token >/dev/null
	$(COMPOSE) up -d --build

down: ## Stop the local stack
	$(COMPOSE) down

logs: ## Follow logs of the local stack
	$(COMPOSE) logs -f

# Run one service on the host against `make up` infrastructure, e.g. `make run-catalog`.
PORT_account := 8001
PORT_catalog := 8002
PORT_inventory := 8003
PORT_marketing := 8004
PORT_sales := 8005
DB = postgresql+psycopg://$(1):$(1)@localhost:5432/$(1)

run-%: ## run-<service>: API with reload on the host
	cd services/$* && set -a && . ../../.dev/jwt.env && set +a && DATABASE_URL=$(call DB,$*) \
	  $(UV) run uvicorn --factory $*.interfaces.api.app:build_app --reload --port $(PORT_$*)

worker-%: ## worker-<service>: outbox relay + consumer on the host
	cd services/$* && DATABASE_URL=$(call DB,$*) $(UV) run gnango-$* worker

migrate-%: ## migrate-<service>: alembic upgrade head
	cd services/$* && DATABASE_URL=$(call DB,$*) $(UV) run gnango-$* migrate

keycloak-sync: ## Apply keycloak/realm-gnango-dev.json settings and users to the running Keycloak
	$(UV) run python scripts/keycloak_dev_sync.py

import-samples: ## Regenerate samples/import (Excel + CSV)
	$(UV) run python samples/import/generate.py

image-%: ## image-<service>: build the container image
	podman build -f Containerfile --build-arg SERVICE=$* -t gnango-$*:dev .

# --- clients (pnpm workspace: web/, mobile/, packages/*) --------------------------------------------------------
PNPM ?= npx -y pnpm@12.26.0

js-install: ## Install web/mobile dependencies
	$(PNPM) install

api-types: ## Export OpenAPI from the services and regenerate the TypeScript client types
	$(UV) run python scripts/export_openapi.py
	$(PNPM) --filter @gnango/api-client generate

web: ## Web app dev server on http://localhost:5173 (needs `make up`)
	$(PNPM) --filter @gnango/web dev

js-test: ## Typecheck + tests of every client package (web, mobile, api-client)
	$(PNPM) -r typecheck
	$(PNPM) -r test

web-build: ## Production build of the web app (web/dist)
	$(PNPM) --filter @gnango/web build

mobile: ## Expo dev server for the mobile app (Expo Go or a dev build; needs `make up` and `make web`)
	cd mobile && npx expo start
