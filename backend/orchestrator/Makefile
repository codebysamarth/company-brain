# Convenience targets. On Windows without `make`, use tasks.ps1: same targets except
# up/down (Docker), which it replaces with `redis` (starts a local Memurai instance).
.PHONY: install up down migrate test run serve tunnel demo smoke

install:      ## Install the package + dev deps into the active environment
	python -m pip install -e .[dev]

up:           ## Start PostgreSQL + Redis
	docker compose up -d

down:         ## Stop PostgreSQL + Redis
	docker compose down

migrate:      ## Apply database migrations (Phase 2+)
	alembic upgrade head

test:         ## Run the test suite
	pytest

run:          ## Run the API (Phase 12+)
	uvicorn orchestrator.app:app --reload

serve:        ## Run the API for a Cloudflare Tunnel (no auto-reload)
	uvicorn orchestrator.app:app --host 127.0.0.1 --port 8000

tunnel:       ## Expose the served API through a Cloudflare quick tunnel
	cloudflared tunnel --url http://localhost:8000

demo:         ## Run the end-to-end demo (Phase 13)
	python scripts/demo.py

smoke:        ## Verify PostgreSQL + Redis are reachable
	python scripts/smoke.py
