# Technical reference

> Technical reference for [Organizational Synapse](../README.md).

## Architecture

```
Collaboration tools (Slack, Teams, Jira, GitHub, Calendar, Confluence, Notion)
        │
        ▼
[Kafka] ── streaming metadata ingestion (KRaft mode, no Zookeeper)
        │  topics: collaboration.events.raw  │  {tenant}.collaboration.events.raw
        ▼
[Airflow DAGs] ── ETL + ML pipelines (schedules below)
   ├── graph_builder_dag      sync_hris → build → metrics → onboarding → silos → risks
   ├── churn_gnn_score / _train, temporal_gnn_score / _train
   ├── succession_dag · equity_dag · org_health_dag · weekly_digest_dag
   ├── knowledge_ingest / knowledge_score · departure_report_dag
   ├── anomaly_detection_dag → risk_scoring_dag (on demand)
   ├── neo4j_import_dag       (optional, triggered by graph_builder_dag)
   └── compliance_dag         quarterly
        │
        ▼
[PostgreSQL] ── schema-per-tenant isolation
   ├── employees              work_email (unique)  hris_source + hris_external_id (unique)  hire_date  left_at  departure_type  reporting_level  pto_days_ytd
   ├── raw_events             90-day retention
   ├── graph_snapshots        365-day retention
   ├── risk_scores            knowledge_risk_scores  succession_recommendations
   ├── churn_scores           temporal_anomaly_scores
   ├── org_health_scores      onboarding_integration_scores
   ├── reorg_scenarios        knowledge_transfer_plans
   ├── departure_impact_reports
   ├── employee_demographics  structural_equity_scores
   ├── digest_config          consent_audit_log  data_retention_purges
   └── public.*               tenants  tenant_api_keys(role)  tenant_usage
        │
        ├──► [Neo4j] (optional) ── Cypher + Graph Data Science
        │
        ├──► [Redis] ── API response cache (TTL 1 h)
        │
        ├──► [FastAPI] ── REST API (port 8001 locally; 8000 inside Docker)
        │
        ├──► [React Dashboard] ── Sigma.js ONA graph (port 5173)
        │
        └──► [MCP server] ── the API as tools for LLM clients (stdio, or HTTP on 8765)
```

## Tech stack

| Layer | Technology |
|---|---|
| Ingestion | Apache Kafka 3.7 (KRaft) + kafka-python |
| Orchestration | Apache Airflow 2.9 (LocalExecutor) |
| Graph processing | NetworkX 3.x + optional Neo4j 5 + GDS |
| ML | Calibrated logistic regression (churn; GAT challenger in PyTorch Geometric) · Isolation Forest with conformal p-values · Theil-Sen + empirical-Bayes shrinkage (entropy trend) · permutation tests with Benjamini–Hochberg (equity, peer departures) |
| HRIS connectors | Workday REST (OAuth 2.0) · BambooHR REST API |
| Knowledge connectors | Confluence Cloud · Notion API |
| Collaboration connectors | Slack Bot API · Microsoft Graph (Teams) · Jira REST · GitHub Webhooks |
| LLM | Anthropic Claude (`claude-sonnet-4-6` by default; `CLAUDE_MODEL` overrides) — NL query, org health briefings, 1:1 suggestions, transfer plan narratives, departure reports, weekly digest |
| Notifications | SendGrid (email digest) · Slack Webhooks (Block Kit) |
| Backend | FastAPI + psycopg2 (RealDictCursor) + Redis |
| Frontend | React 18 + Vite 5 + Sigma.js 3 + Recharts + TanStack Query |
| Database | PostgreSQL 15 (schema-per-tenant) |
| Billing | Stripe webhooks |
| Observability | Prometheus + Grafana |
| Infrastructure | Docker Compose |

## Repository structure

```
org-synapse/
├── demo.ps1                    # One-command launcher (Windows/PowerShell)
├── Makefile                    # make api · make test · make lint · make mcp …
├── docker-compose.yml
├── pyproject.toml              # Package, pytest, ruff and mypy configuration
├── requirements.txt            # Full install · requirements-ci.txt: the CI subset
├── .env.example
├── .mcp.json                   # Registers the MCP server for Claude Code
│
├── docs/                       # Index: docs/README.md
│   ├── SETUP.md · DEVELOPMENT.md · ENGINEERING.md     # run it, test it, change it
│   ├── ARCHITECTURE.md · TECHNICAL_REFERENCE.md · API.md · MCP.md
│   ├── MATH_MODEL.md · MODEL.md · MODEL_CARD_CHURN.md · VALIDATION.md
│   ├── FEATURES.md · PRIVACY.md · DPIA_THREAT_MODEL.md
│   ├── BUSINESS_VALUE.md · Business.md · PITCH.md
│   ├── Decisions.md · LESSONS_LEARNED.md
│   └── screenshots/            # Dashboard captures used in README and docs
│
├── ingestion/
│   ├── producers/              # Kafka producers (synthetic + real-API + multi-tenant)
│   ├── connectors/             # Confluence · Notion · HRIS (Workday / BambooHR)
│   ├── consumers/              # edge_consumer.py → raw_events
│   └── schemas/                # CollaborationEvent (Pydantic v2)
│
├── etl/
│   ├── schedule.py             # Shared upstream crons + execution_date_fn for cross-DAG sensors
│   ├── dags/                   # 13 files, 17 Airflow DAGs
│   │   ├── graph_builder_dag.py        # daily: sync_hris → build → onboarding → silos → risks
│   │   ├── churn_risk_dag.py           # churn_gnn_train (weekly) + churn_gnn_score (daily)
│   │   ├── succession_dag.py           # + generate_transfer_plans task
│   │   ├── equity_dag.py               # DEI structural equity (weekly)
│   │   ├── weekly_digest_dag.py        # email + Slack digest (Sundays 23:00)
│   │   ├── departure_report_dag.py     # daily departure detection
│   │   └── ...
│   ├── tasks/                  # Pure Python task functions (importable outside Airflow)
│   │   ├── compute_onboarding.py
│   │   ├── compute_equity.py
│   │   ├── generate_transfer_plans.py
│   │   └── generate_departure_report.py
│   └── templates/
│       └── digest_email.html   # HTML email template
│
├── graph/
│   ├── builder.py              # NetworkX DiGraph from edge list
│   ├── edge_weights.py         # Channel × direction semantic weights ω (shared by every edge loader)
│   ├── metrics.py              # Betweenness (exact + k-pivot), degree, clustering
│   ├── silo_detector.py        # Department silos via size-corrected homophily index
│   ├── equity_stats.py         # Group permutation tests + Benjamini–Hochberg (structural equity)
│   ├── risk_scorer.py          # SPOF score, flags and P(critical) (α β γ δ env-configurable)
│   ├── succession.py           # Structural compatibility scoring
│   ├── scenario_simulator.py   # Multi-operation reorg What-If engine
│   ├── team_optimizer.py       # Greedy set-cover team composition
│   ├── org_health.py           # Composite 0–100 health score + Claude narrative
│   └── compliance.py           # GDPR audit, retention purge, Article 20 export
│
├── ml/
│   ├── stats.py                # Benjamini–Hochberg, q-values, permutation p-values
│   ├── churn/
│   │   ├── model.py            # Calibrated logistic regression, temporal folds, champion selection
│   │   ├── contagion.py        # Peer-departure exposure + sequential permutation test
│   │   └── pipeline.py         # Point-in-time feature log, training, daily scoring
│   ├── gnn/
│   │   ├── feature_builder.py  # 11-feature node matrix (graph + HRIS fields)
│   │   └── model.py            # Graph Attention Network (challenger)
│   ├── anomaly/
│   │   └── isolation_forest.py # Conformal p-values against the org's recent history
│   └── features/
│       ├── changepoint.py      # Sudden-withdrawal detection (recent vs. personal NB baseline)
│       └── feature_extractor.py # Robust, shrunk entropy trend + graph features
│
├── api/
│   ├── main.py                 # FastAPI app + all router registrations
│   ├── deps.py                 # get_db · get_tenant_db · require_role()
│   ├── tenant.py               # Multi-tenant provisioning + TenantContext(role)
│   └── routers/
│       ├── graph.py            # /graph/*
│       ├── risk.py             # /risk/*
│       ├── alerts.py           # /alerts/* + /alerts/departures
│       ├── succession.py       # /succession/* + transfer plan endpoints
│       ├── manager.py          # /manager/team  /manager/team/{id}/suggestions
│       ├── onboarding.py       # /onboarding/cohort  /onboarding/employee/{id}/history
│       ├── scenarios.py        # /scenarios CRUD + /scenarios/{id}/compute + /compare
│       ├── teams.py            # /teams/optimize  /teams/departments  /teams/domains
│       ├── equity.py           # /equity/centrality-distribution  /succession-check
│       ├── org_health.py       # /org-health/*
│       ├── query.py            # POST /query/natural
│       ├── compliance.py       # /compliance/* + /compliance/departure/{id}
│       ├── admin.py            # /admin/tenants  /admin/digest-config
│       ├── billing.py          # /billing/*
│       ├── connectors.py       # /connectors/*
│       ├── knowledge.py        # /knowledge/*
│       ├── internal.py         # POST /internal/alerts/broadcast
│       └── ws.py               # WS /alerts/live
│
├── mcp_server/                 # MCP server: 34 tools over the REST API (docs/MCP.md)
│   ├── server.py               # Tools, resources, prompts
│   └── client.py               # HTTP client for the API + app deep links
│
├── frontend/src/
│   ├── components/
│   │   ├── OrgGraph.jsx             # Sigma.js WebGL graph
│   │   ├── CriticalNodePanel.jsx    # Top SPOF employees
│   │   ├── TeamMemberCard.jsx       # Manager view — traffic-light per direct report
│   │   ├── TransferPlanPanel.jsx    # 90-day transfer plan checklist
│   │   ├── DepartureReportModal.jsx # Post-departure impact report
│   │   ├── DigestConfigPanel.jsx    # Email + Slack digest configuration
│   │   ├── ChatPanel.jsx            # NL query chat UI
│   │   └── OrgHealthCard.jsx        # Org health score card
│   └── pages/
│       ├── Dashboard.jsx            # KPI cards + graph + critical panel
│       ├── EmployeeDetail.jsx       # Ego network + SPOF trend + What-If + transfer plan
│       ├── ManagerView.jsx          # /manager  — direct report risk view
│       ├── OnboardingTracker.jsx    # /onboarding — cohort scatter + at-risk table
│       ├── ScenarioPlanner.jsx      # /scenarios — reorg scenario builder + impact
│       ├── TeamOptimizer.jsx        # /teams — constraint-based team composition
│       ├── EquityDashboard.jsx      # /equity — structural equity by demographic group
│       └── AdminPanel.jsx           # /admin — tenant management + digest config
│
├── data/
│   ├── migrations/             # 21 SQL migrations (000 → 020), applied in order
│   └── synthetic/              # Generated sample CSVs (edges, employees)
│
├── scripts/
│   ├── seed_dev.py             # 13-step dev seed (graph + HRIS + onboarding + succession
│   │                           #   + transfer plans + demographics + equity + org health
│   │                           #   + departure simulation)
│   ├── generate_org_data.py    # Synthetic collaboration data → data/synthetic/ and Postgres
│   ├── fetch_external_data.py  # SNAP email-Eu-core for the real-network tests
│   ├── import_employee_identities.py  # Link employees to work e-mail / HRIS IDs (dry run by default)
│   ├── migrate_tenants.py      # Bring tenant schemas up to the current migrations
│   └── reset_db.py
│
└── tests/
    ├── unit/                   # No database or Kafka needed
    ├── validation/             # Model evaluators against planted ground truth and SNAP data
    ├── integration/            # Needs docker-compose (pytest -m integration)
    └── performance/            # Locust load test
```

## Airflow pipelines

All times UTC. A DAG that waits on another uses an `ExternalTaskSensor` pointed at the upstream's latest run (`etl/schedule.py`).

```
graph_builder_dag        02:00 daily
  sync_hris_data → check_raw_events → build_graph → compute_metrics
    → compute_onboarding → detect_silos → score_risks → flag_spof_critical
    → trigger_neo4j_import;  score_risks → detect_sudden_withdrawal → broadcast_alerts

churn_gnn_score          02:30 daily       [waits: graph_builder_dag.compute_metrics]
  score_employees (feature log + calibrated scores) → peer_contagion
churn_gnn_train          02:00 Sundays     train_model (logistic regression; GAT if CHURN_MODEL=gat)

temporal_gnn_score       02:00 daily       [waits: graph_builder_dag.compute_metrics]
temporal_gnn_train       03:00 Sundays

knowledge_ingest         00:30 daily       Confluence + Notion metadata
knowledge_score          01:00 daily       [waits: knowledge_ingest, graph_builder_dag]

succession_dag           04:00 Sundays     [waits: graph_builder_dag.compute_metrics]
  compute_succession → generate_transfer_plans → log_summary

equity_dag               04:30 Sundays     [waits: graph_builder_dag.flag_spof_critical]
  compute_equity

org_health_dag           06:00 Mondays     [waits: graph_builder_dag.compute_metrics]
  compute_health → generate_brief → deliver_brief

weekly_digest_dag        23:00 Sundays     [waits: org_health_dag.compute_health]
  compile_digest_data → generate_digest_narrative → send_email_digest ∥ send_slack_digest

departure_report_dag     06:00 daily
  detect_departures → generate_reports → broadcast_departure_alerts

anomaly_detection_dag    03:00 Mondays     → triggers risk_scoring_dag
neo4j_import_dag         on demand         triggered by graph_builder_dag
compliance_dag           08:00 on 1 Jan, Apr, Jul, Oct
```
