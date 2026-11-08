# SocialPilot AI — developer entry points
SHELL := powershell
COMPOSE := docker compose

.PHONY: help build up down logs ps test migrate revision lint shell dbshell

help: ## Show help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-12s %s\n", $$1, $$2}'

build: ## Build all images
	$(COMPOSE) build

up: ## Start the full stack
	$(COMPOSE) up -d --build

down: ## Stop the stack
	$(COMPOSE) down

ps: ## Show running services
	$(COMPOSE) ps

logs: ## Tail logs (all services)
	$(COMPOSE) logs -f --tail=100

test: ## Run backend tests inside the api container
	$(COMPOSE) exec -T api pytest -v

migrate: ## Apply database migrations
	$(COMPOSE) exec -T api alembic upgrade head

revision: ## Create a new migration (make revision m="message")
	$(COMPOSE) exec -T api alembic revision --autogenerate -m "$(m)"

lint: ## Run ruff on the backend
	$(COMPOSE) exec -T api ruff check .

shell: ## Open a shell in the api container
	$(COMPOSE) exec api bash

dbshell: ## Open a psql shell
	$(COMPOSE) exec postgres psql -U $${POSTGRES_USER:-socialpilot} -d $${POSTGRES_DB:-socialpilot}
