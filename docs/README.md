# Documentation — Organizational Synapse

Start with the [project README](../README.md). The pages below are grouped by what you want to do.

**Run and use it**

| Document | Read it if you want to… |
|---|---|
| [SETUP.md](SETUP.md) | install it, start the stack and find each service's address |
| [FEATURES.md](FEATURES.md) | see the signals, roles, multi-tenant mode and roadmap |
| [API.md](API.md) | find an endpoint |
| [MCP.md](MCP.md) | connect an LLM client (Claude Code / Desktop, agents) to the API and the app |

**Understand how it works**

| Document | Read it if you want to… |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | understand the components, data flow, storage, tenancy and privacy boundaries |
| [TECHNICAL_REFERENCE.md](TECHNICAL_REFERENCE.md) | see the stack, the repository layout and every Airflow schedule |
| [MATH_MODEL.md](MATH_MODEL.md) | see every formula exactly as implemented, plus where the spec and code differ |
| [VALIDATION.md](VALIDATION.md) | see how each model was tested and the results, unfavorable ones included |
| [MODEL.md](MODEL.md) | read the research foundation: theory, literature and the v2/v3 corrections |
| [MODEL_CARD_CHURN.md](MODEL_CARD_CHURN.md) | check the churn model's intended use, evaluation, limitations and fairness |

**Work on the code**

| Document | Read it if you want to… |
|---|---|
| [ENGINEERING.md](ENGINEERING.md) | learn the conventions, local setup, quality gates and how to add a score |
| [DEVELOPMENT.md](DEVELOPMENT.md) | run the tests, linters and coverage |
| [Decisions.md](Decisions.md) | look up why each technology and design choice was made (ADR-style) |
| [LESSONS_LEARNED.md](LESSONS_LEARNED.md) | learn what went wrong, what changed, and what's still open |
| [thesis/](thesis/README.md) | read the whole project as an academic review, in English or Spanish (PDF) |

**Privacy and compliance**

| Document | Read it if you want to… |
|---|---|
| [PRIVACY.md](PRIVACY.md) | see the safeguards in one page |
| [DPIA_THREAT_MODEL.md](DPIA_THREAT_MODEL.md) | review the GDPR Art. 35 DPIA and threat model |

**Business**

| Document | Read it if you want to… |
|---|---|
| [BUSINESS_VALUE.md](BUSINESS_VALUE.md) | estimate and prove the value: levers, worked example, 90-day pilot, KPIs |
| [Business.md](Business.md) | read the market, ICP, pricing, GTM and competitive landscape |
| [PITCH.md](PITCH.md) | have the buyer-facing narrative for HR leaders |

---

## Screenshots

Captured from a live instance seeded with `scripts/seed_dev.py` (120 synthetic employees). Viewport 1600 × 1000.

| | |
|---|---|
| **Dashboard.** KPIs, silo alerts, collaboration graph<br>![](screenshots/dashboard.png) | **Collaboration graph.** Node size = bridging, color = SPOF risk<br>![](screenshots/dashboard-graph.png) |
| **Employee detail.** SPOF components and ego network<br>![](screenshots/employee-detail.png) | **Employee detail.** Risk trend, What-If, transfer plan<br>![](screenshots/employee-whatif.png) |
| **People roster.** Org-wide SPOF and leave risk<br>![](screenshots/people-roster.png) | **My Team.** Manager traffic-light view<br>![](screenshots/manager-view.png) |
| **Reorg scenarios.** Before/after structural impact<br>![](screenshots/scenario-planner.png) | **Team builder.** Greedy set-cover compositions<br>![](screenshots/team-optimizer.png) |
| **Structural equity.** Centrality by group<br>![](screenshots/equity-dashboard.png) | **API.** FastAPI Swagger UI<br>![](screenshots/api-swagger.png) |

To refresh them, start Postgres, the API and Vite (see [ENGINEERING §3.2](ENGINEERING.md#32-minimum-stack-for-frontend-work)), then capture each route at 1600 × 1000 with Playwright or any headless browser.
