.PHONY: help up down seed seed-demo seed-dev graph api frontend mcp test test-unit test-int lint format

PYTHON = python
UVICORN = uvicorn

help:
	@echo ""
	@echo "Org Synapse — available targets"
	@echo "────────────────────────────────────────────────────────"
	@echo "  make up           Start all infrastructure (Docker)"
	@echo "  make down         Stop and remove containers"
	@echo "  make seed         Generate synthetic data (200 employees, 90 days)"
	@echo "  make seed-demo    Generate demo scenario (120 employees, 90 days)"
	@echo "  make seed-dev     Full dev seed: graph, HRIS, succession, equity, health"
	@echo "  make graph        Build graph snapshot for today"
	@echo "  make api          Start FastAPI backend (port 8001, where Vite proxies /api)"
	@echo "  make frontend     Start React dev server (port 5173)"
	@echo "  make mcp          Start the MCP server over streamable HTTP (port 8765)"
	@echo "  make test         Run unit + validation tests (what CI runs)"
	@echo "  make test-unit    Run unit tests only (no Docker required)"
	@echo "  make test-int     Run integration tests (requires docker-compose up)"
	@echo "  make lint         Ruff lint + format check (same scope as CI)"
	@echo "  make format       Apply ruff formatting"
	@echo "────────────────────────────────────────────────────────"
	@echo ""

# ─── Infrastructure ───────────────────────────────────────────────────────────

up:
	docker-compose up -d
	@echo "Waiting for services to be healthy…"
	@sleep 10
	@echo "Done. Airflow UI: http://localhost:8088 | Adminer: http://localhost:8081"

down:
	docker-compose down

# ─── Data ─────────────────────────────────────────────────────────────────────

seed:
	$(PYTHON) scripts/generate_org_data.py \
		--employees 200 \
		--days 90 \
		--seed 42

seed-demo:
	$(PYTHON) scripts/generate_org_data.py \
		--employees 120 \
		--days 90 \
		--departments "Engineering:0.5,Sales:0.33,HR:0.17" \
		--seed 42
	@echo "Demo dataset generated."
	@echo "Connectors and withdrawing employee logged above."

seed-dev:
	$(PYTHON) scripts/seed_dev.py --employees 120 --days 60

# ─── Graph ────────────────────────────────────────────────────────────────────

graph:
	$(PYTHON) graph/builder.py --date $(shell date +%Y-%m-%d)

# ─── API ──────────────────────────────────────────────────────────────────────

api:
	$(UVICORN) api.main:app --reload --port 8001

# ─── Frontend ─────────────────────────────────────────────────────────────────

frontend:
	cd frontend && npm run dev

# ─── MCP server ───────────────────────────────────────────────────────────────

mcp:
	$(PYTHON) -m mcp_server --transport streamable-http --port 8765

# ─── Tests ────────────────────────────────────────────────────────────────────

test:
	pytest tests/unit/ tests/validation/ -m "not integration"

test-unit:
	pytest tests/unit/ -v

test-int:
	pytest tests/integration/ -m integration -v

# ─── Lint ─────────────────────────────────────────────────────────────────────

PY_SRC = api etl graph ingestion mcp_server ml scripts tests

lint:
	ruff check $(PY_SRC)
	ruff format --check $(PY_SRC)

format:
	ruff format $(PY_SRC)
