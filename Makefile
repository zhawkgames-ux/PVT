# One-word commands for common tasks. Run them from the repository root, e.g. `make test`.
# Needs Python 3.12+ and Node.js 24.15+ (the repo pins Node in .nvmrc, so run `nvm use` first).

BACKEND := backend
FRONTEND := frontend

.PHONY: help setup setup-backend setup-frontend dev-backend dev-frontend \
        test test-backend test-frontend lint refresh-directory

help: ## List the available commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  make %-18s %s\n", $$1, $$2}'

setup: setup-backend setup-frontend ## Install everything (first run)

setup-backend: ## Create the Python virtual environment and install dependencies
	cd $(BACKEND) && python3 -m venv .venv && .venv/bin/pip install --upgrade pip \
		&& .venv/bin/pip install -r requirements-dev.txt
	@test -f $(BACKEND)/.env || (cp $(BACKEND)/.env.example $(BACKEND)/.env \
		&& echo "Created backend/.env from the template: now set SEC_USER_AGENT in it.")

setup-frontend: ## Install the Node packages
	cd $(FRONTEND) && npm install
	@test -f $(FRONTEND)/.env.local || (cp $(FRONTEND)/.env.example $(FRONTEND)/.env.local \
		&& echo "Created frontend/.env.local from the template.")

dev-backend: ## Run the API at http://127.0.0.1:8000 (reloads on save)
	cd $(BACKEND) && .venv/bin/uvicorn app.main:create_app --factory --reload \
		--host 127.0.0.1 --port 8000

dev-frontend: ## Run the web app at http://localhost:3000 (reloads on save)
	cd $(FRONTEND) && npm run dev

test: test-backend test-frontend ## Run every test suite

test-backend: ## Backend tests (pytest)
	cd $(BACKEND) && .venv/bin/pytest

test-frontend: ## Frontend tests (Vitest)
	cd $(FRONTEND) && npm test

lint: ## Lint and type-check both apps
	cd $(BACKEND) && .venv/bin/ruff check . && .venv/bin/ruff format --check .
	cd $(FRONTEND) && npm run lint && npm run typecheck

refresh-directory: ## Download the SEC company directory into the local cache now
	cd $(BACKEND) && .venv/bin/python -m app.cli refresh-directory
