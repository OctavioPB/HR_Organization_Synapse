# API reference

> Technical reference for [Organizational Synapse](../README.md). The interactive schema is at `http://localhost:8001/docs` when the API runs locally.

> **Access control:** the data routes don't check credentials yet. Keep the API on a private network or behind an authenticating gateway; see [ARCHITECTURE §4](ARCHITECTURE.md#4-multi-tenancy-and-access-control).

### Graph & risk

| Method | Endpoint | Description |
|---|---|---|
| GET | `/graph/snapshot` | Full org graph for a snapshot date |
| GET | `/graph/employee/{id}` | 2-hop ego network |
| GET | `/graph/communities` | Louvain communities with silo flag |
| GET | `/graph/path` | Shortest collaboration path between two people (≤ 6 hops) |
| GET | `/graph/reachability/{id}` | Everyone reachable within N hops (1–4) |
| GET | `/graph/knowledge-islands` | People with very few collaboration ties |
| GET | `/graph/temporal/flow` | Weekly metric time series for one employee |
| GET | `/graph/temporal/anomalies` | Temporal anomaly scores |
| GET | `/risk/scores` | Top-N employees by SPOF score |
| GET | `/risk/critical-nodes` | Employees above SPOF threshold |
| GET | `/risk/employee/{id}/history` | 30-day SPOF trend |
| POST | `/risk/simulate` | What-If: single-employee removal |
| GET | `/risk/churn-scores` | Calibrated 90-day departure probabilities |
| GET | `/risk/employee/{id}/churn` | One person's churn score history (up to 90 days) |
| GET | `/alerts/silos` | Active silo alerts |
| GET | `/alerts/silos/{id}/members` | Members of one silo alert |
| GET | `/alerts/entropy` | Connectivity anomaly alerts |
| GET | `/alerts/departures` | Departure impact reports (ready) |
| GET | `/alerts/history` | All alerts in last N days |
| WS | `/alerts/live` | Real-time WebSocket stream |

### Prescriptive outputs

| Method | Endpoint | Description |
|---|---|---|
| GET | `/manager/list` | Managers with direct reports |
| GET | `/manager/team` | Traffic-light risk view for direct reports |
| GET | `/manager/team/{id}/suggestions` | Claude 1:1 conversation suggestions |
| GET | `/onboarding/cohort` | New hire integration scores vs. tenure cohort |
| GET | `/onboarding/employee/{id}/history` | Integration score time series |
| POST | `/scenarios` | Create a reorg scenario |
| POST | `/scenarios/{id}/compute` | Run multi-operation structural simulation |
| GET | `/scenarios` | List saved scenarios |
| GET | `/scenarios/compare?ids=...` | Side-by-side impact comparison (up to 4) |
| GET | `/scenarios/{id}` | Full scenario + impact report |
| POST | `/teams/optimize` | Greedy team composition optimizer |
| GET | `/teams/optimize/export` | Export one proposed team composition as CSV |
| GET | `/teams/departments` | Available departments for team builder |
| GET | `/teams/domains` | Available knowledge domains |
| GET | `/equity/centrality-distribution` | Centrality by demographic group (aggregates only) |
| GET | `/equity/succession-check/{id}` | Succession candidate diversity check |
| POST | `/equity/import-demographics` | Import anonymised group labels |
| GET | `/succession/{id}/transfer-plan` | 90-day knowledge transfer plan |
| GET | `/succession/{id}/transfer-plan/export.csv` | Export plan as CSV |
| GET | `/compliance/departure/{id}` | Full departure impact report + narrative |

### Intelligence

| Method | Endpoint | Description |
|---|---|---|
| GET | `/knowledge/scores` | Knowledge risk scores |
| GET | `/knowledge/employee/{id}` | Full knowledge profile |
| GET | `/knowledge/domains` | Knowledge domains, contributor counts, sole experts |
| GET | `/knowledge/impact/{id}` | Plain-language impact of this person's departure on knowledge |
| GET | `/succession/employee/{id}` | Succession candidates for one person |
| GET | `/succession/recommendations` | Succession candidates for top SPOF employees |
| GET | `/org-health/score` | Latest composite org health score |
| GET | `/org-health/trend` | Weekly trend |
| GET | `/org-health/briefing` | AI executive briefing |
| POST | `/query/natural` | Natural language query via Claude |

### Admin & billing

| Method | Endpoint | Description |
|---|---|---|
| POST | `/admin/tenants` | Provision tenant + API key |
| GET/DELETE | `/admin/tenants/{id}` | Read or deactivate a tenant |
| PATCH | `/admin/tenants/{id}/plan` | Change a tenant's plan |
| POST | `/admin/tenants/{id}/api-keys` | Issue an API key (with role) |
| DELETE | `/admin/tenants/{id}/api-keys/{key_id}` | Revoke an API key |
| GET | `/admin/usage` | Event usage across tenants for a month |
| POST | `/admin/dev/seed` · `/admin/dev/reset` | Seed or reset the demo database (development only) |
| GET | `/admin/digest-config` | Digest delivery configuration |
| POST | `/admin/digest-config` | Update recipients + Slack webhook |
| GET | `/billing/usage` | Current-month event count |
| POST | `/billing/webhook` | Stripe webhook; needs `STRIPE_WEBHOOK_SECRET`, rejects signatures older than 5 minutes |

All admin routes need the `X-Admin-Key` header to match `ADMIN_SECRET_KEY`; without that variable they return 503.

### Compliance

| Method | Endpoint | Description |
|---|---|---|
| GET | `/compliance/data-audit` | Catalogue of the personal data the system stores |
| GET | `/compliance/data-export/{id}` | GDPR Art. 20 export for one employee |
| PATCH | `/compliance/consent/{id}` | Record a consent change |
| POST | `/compliance/purge` | Run the retention purge (admin key) |
| GET | `/compliance/purge-history` | Past purges |
| GET | `/compliance/report` | Quarterly compliance report (HTML) |

### Connectors and platform

| Method | Endpoint | Description |
|---|---|---|
| GET | `/connectors/status` | Health of each configured connector |
| POST | `/connectors/slack/events` | Slack Events API receiver |
| POST | `/connectors/github/webhook` | GitHub webhook receiver |
| POST | `/internal/alerts/broadcast` | Airflow → dashboard alert fan-out (`X-Internal-Key` when `INTERNAL_API_KEY` is set) |
| GET | `/internal/ws/status` | Active WebSocket connections in this worker |
| GET | `/health` | Liveness check |
