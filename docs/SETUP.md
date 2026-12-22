# Setup

> Technical reference for [Organizational Synapse](../README.md).

## Quick start

### Prerequisites

- Docker Desktop (running)
- Python 3.11+
- Node.js 20+

### Option A — one command (recommended)

```powershell
# Windows / PowerShell
.\demo.ps1
```

`demo.ps1` kills port conflicts, loads `.env`, starts all Docker services, waits for health checks, opens the API and Vite dev server in separate windows, then opens the browser.

After the browser opens, seed all demo data in a separate terminal:

```bash
python scripts/seed_dev.py --employees 120 --days 60
```

The seed runs 13 steps: graph build, HRIS enrichment, knowledge domains, onboarding scores, succession planning, transfer plans, employee demographics, equity scores, org health score, and a simulated departure with impact report.

### Option B — manual

**1. Environment**

```bash
cp .env.example .env
# Set ANTHROPIC_API_KEY for NL queries, briefings, and digest narratives.
# Set ADMIN_SECRET_KEY to enable the admin API (seed/reset, tenants).
```

**2. Infrastructure**

```bash
docker compose up -d
```

**3. Python dependencies**

```bash
pip install -r requirements.txt
```

**4. Apply database migrations**

```bash
for f in data/migrations/*.sql; do
  docker exec -i org-synapse-postgres-1 psql -U opb -d org_synapse < "$f"
done
```

**5. Seed data**

```bash
python scripts/seed_dev.py --employees 120 --days 60
```

**6. Start API**

```bash
uvicorn api.main:app --reload --port 8001   # or: make api
# Docs: http://localhost:8001/docs
# Port 8001: the Vite dev server proxies /api there, and it avoids Windows ghost sockets on 8000
```

**7. Start dashboard**

```bash
cd frontend && npm install && npm run dev
# http://localhost:5173
```

## Service URLs

| Service | URL | Credentials |
|---|---|---|
| **Dashboard** | http://localhost:5173 | — |
| **My Team** (manager view) | http://localhost:5173/manager | — |
| **Onboarding Tracker** | http://localhost:5173/onboarding | — |
| **Reorg Scenarios** | http://localhost:5173/scenarios | — |
| **Team Optimizer** | http://localhost:5173/teams | — |
| **DEI Equity** | http://localhost:5173/equity | — |
| **Admin Panel** | http://localhost:5173/admin | — |
| API (FastAPI) | http://localhost:8001 | — |
| API Docs (Swagger) | http://localhost:8001/docs | — |
| MCP server (optional) | http://127.0.0.1:8765/mcp | — (`make mcp`; see [MCP.md](MCP.md)) |
| Airflow | http://localhost:8088 | admin / admin |
| Grafana | http://localhost:3000 | admin / admin |
| Prometheus | http://localhost:9090 | — |
| Neo4j Browser | http://localhost:7474 | neo4j / changeme |
| Adminer (DB UI) | http://localhost:8081 | — |
| PostgreSQL | localhost:5433 | — |
| Redis | localhost:6380 | — |
