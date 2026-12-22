# Signals, roles and operating modes

> Technical reference for [Organizational Synapse](../README.md).

## Core mechanism

Synapse ingests collaboration metadata (Slack, Teams, Jira, GitHub, Confluence, Notion) as directed edges — `{who} → {whom}`, `{channel}`, `{timestamp}`. No message content, no email bodies, no file contents. Only structure.

Daily and weekly ML pipelines derive:

| Signal | Method |
|---|---|
| **SPOF score** | Undirected betweenness + cross-department bridging + (1 − clustering) − entropy trend, each as a rank percentile (formula below) |
| **Knowledge risk** | Sole-expert fraction × document volume × domain breadth, fused with SPOF score |
| **Churn probability** | Calibrated logistic regression on point-in-time features (graph, HRIS, peer exposure; 90-day horizon). The graph attention network is a challenger, adopted only if it beats it on held-out data. See [MATH_MODEL §9.1](MATH_MODEL.md#91-calibrated-churn-model-default) and [MODEL_CARD_CHURN.md](MODEL_CARD_CHURN.md) |
| **Withdrawal** | Entropy trend: Theil-Sen slope shrunk by its noise, flagged only when P(slope < −0.05) ≥ 0.9; plus a sudden-withdrawal alert when recent weeks fall far below the person's own baseline |
| **Silo detection** | Per-department Coleman homophily index: internal share of collaboration vs. what random mixing gives a department of that size |
| **Org health** | Composite 0–100 weekly score (brokerage concentration, silo exposure, withdrawal share, fragmentation) with AI executive briefing |

Outputs are prescriptive: succession cross-training plans, 90-day knowledge transfer schedules, reorg what-if simulations, onboarding cohort alerts, departure impact forecasts.

## Use it from an LLM (MCP)

`mcp_server/` exposes the API and the web app to MCP clients as 34 tools, mostly read-only. They cover people search, SPOF risk, what-if departures, silos, churn, succession, reorg scenarios, team building and equity. The server also offers model docs as resources and three ready-made prompts. It calls the REST API, so the API's roles, consent filters and k-anonymity rules apply unchanged.

```bash
python -m mcp_server                                   # stdio; Claude Code picks it up from .mcp.json
python -m mcp_server --transport streamable-http       # http://127.0.0.1:8765/mcp
```

Setup, configuration, the tool list and what is deliberately *not* exposed are in [docs/MCP.md](MCP.md).

## SPOF score formula

```
SPOF_score = clip( α × R(betweenness)
                 + β × R(cross_department_edge_ratio)
                 + γ × R(1 − clustering_coefficient)
                 − δ × R(entropy_trend), 0, 1 )      R = percent rank
```

Weights are configurable (`SPOF_ALPHA`, `SPOF_BETA`, `SPOF_GAMMA`, `SPOF_DELTA`). Default: 0.50 / 0.325 / 0.05 / 0.125, fitted to measured removal damage. Betweenness is undirected; each term is a rank percentile; `critical` additionally requires P(critical) ≥ 0.9 under an event bootstrap, otherwise `critical_uncertain`. Flags: `critical` ≥ 0.7 (and P(critical) ≥ 0.9) · `critical_uncertain` ≥ 0.7 otherwise · `warning` 0.5–0.7 · `elevated` 0.4–0.5 · `withdrawing` below 0.4 with a confident withdrawal trend · `normal` otherwise.

**Enhanced SPOF** fuses the graph score with the knowledge risk score (sole-expert fraction, document volume, domain breadth).

## Org health score

```
composite_risk = 0.20 × silo_risk           size-weighted mean positive homophily across departments
              + 0.35 × spof_risk           share of all brokerage held by the top 5 % (rescaled: even spread = 0)
              + 0.20 × entropy_risk        share of employees whose interaction diversity is falling
              + 0.25 × fragmentation_risk  1 − exp(−1.5 · (components − 1))

health_score = (1 − composite_risk) × 100   [0–100]
```

Tiers: `healthy` ≥ 80 · `caution` 60–79 · `at_risk` 40–59 · `critical` < 40. Every component is an absolute property of the network, so scores are comparable week to week and across organizations. Derivations are in [MATH_MODEL.md §11](MATH_MODEL.md#11-org-health-score).

A Monday morning digest delivers the score, top risk signals, and one Claude-authored recommendation via email and Slack. Configure recipients in Admin → Digest Config.

## Roles

The `role` field on `tenant_api_keys` is meant to control data visibility:

| Role | Access |
|---|---|
| `hr_admin` | Full access — individual scores, names, churn probabilities, transfer plans |
| `executive` | Department-level aggregates only — no individual names or scores |
| `analyst` | Anonymised graph topology — no names, no scores |
| `manager` | Direct reports only — traffic-light status and AI suggestions, no raw scores |

Provision role-specific keys via `POST /admin/tenants/{id}/api-keys`.

> **Status (December 2026): designed, not yet enforced on data routes.** The data routers use `get_db`, a single-tenant connection that checks no credentials, so `X-Tenant-ID`, `X-Api-Key` and the key's role are ignored there and every caller is treated as `hr_admin`. Only `/billing/usage` resolves the tenant and only the scenario writes call `require_role`. Until that changes, keep the API on a private network or behind an authenticating gateway. See [LESSONS_LEARNED 2.9](LESSONS_LEARNED.md#29-an-access-model-documented-but-not-wired-in-).

## Multi-tenant mode

Each tenant gets an isolated PostgreSQL schema (`tenant_{slug}`), and `get_tenant_db` switches `search_path` per request from the `X-Tenant-ID` + `X-Api-Key` headers. Provisioning and billing work today; the data routes don't use `get_tenant_db` yet (see the note under Roles).

```bash
# Provision a tenant
curl -X POST http://localhost:8001/admin/tenants \
  -H "X-Admin-Key: $ADMIN_SECRET_KEY" \
  -H "Content-Type: application/json" \
  -d '{"slug": "acme-corp", "name": "Acme Corp", "plan": "pro"}'
# → returns raw_api_key (shown once)

# Authenticate
curl http://localhost:8001/billing/usage \
  -H "X-Tenant-ID: <uuid>" \
  -H "X-Api-Key: <raw-key>"
```

## Roadmap

**Near-term**

- Production OAuth flows for real Slack, Teams, Jira, and GitHub connectors (currently: API-backed synthetic producers)
- Temporal GNN: replace static node features with time-series embeddings so the churn model sees velocity, not snapshots
- Headless mode: decouple the Airflow DAGs from Docker Compose so the pipeline can run in any orchestration environment (Kubernetes, Prefect, Dagster)

**Medium-term**

- Real-time graph updates: bypass the daily DAG batch cycle for high-frequency events (Slack + GitHub) using the Kafka consumer to write graph deltas directly
- Fine-tuned SPOF thresholds: per-tenant calibration based on historical departure data rather than fixed global defaults
- Manager nudge system: proactive Slack DMs to managers when a direct report's SPOF score crosses a threshold — not just in the weekly digest

**Long-term**

- Federated deployment: each business unit runs its own graph pipeline with aggregated cross-unit visibility at the executive tier
- Comparative benchmarks: anonymised cross-tenant percentile ranks so an org health score of 72 is interpretable against industry peers
- Active intervention tracking: close the loop by recording whether a suggested knowledge transfer plan was executed and whether it moved the SPOF score

---

*OPB · Octavio Pérez Bravo · Data & AI Strategy Architect*
