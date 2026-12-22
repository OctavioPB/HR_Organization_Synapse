# Organizational Synapse

> **See which people hold your organization together, before one of them leaves.**

[![CI](https://github.com/OctavioPB/HR_Organization_Synapse/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/OctavioPB/HR_Organization_Synapse/actions/workflows/ci.yml)
![Status: Working prototype](https://img.shields.io/badge/status-Working%20prototype-C8982A?style=flat-square)
![Python 3.11+](https://img.shields.io/badge/Python%203.11%2B-003366?style=flat-square)
![FastAPI](https://img.shields.io/badge/FastAPI-003366?style=flat-square)
![React 18](https://img.shields.io/badge/React%2018-003366?style=flat-square)
![Kafka](https://img.shields.io/badge/Kafka-003366?style=flat-square)
![Airflow](https://img.shields.io/badge/Airflow-003366?style=flat-square)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-003366?style=flat-square)
![License: MIT](https://img.shields.io/badge/license-MIT-555555?style=flat-square)

Organizational Synapse maps how people really collaborate and shows HR where knowledge is concentrated, which teams are drifting apart and what would happen if a key person left. It uses only who works with whom, never what they say.

## The problem

HR usually hears about structural problems last. A senior engineer leaves and two teams lose their only link. Two departments stop working together months before a project slips. Surveys show how people feel; they do not show how much the company depends on each of them.

## What it does

| Feature | What it gives you |
|---|---|
| **Key-person risk** | People whose departure would disconnect teams, with the level of certainty |
| **Knowledge risk** | Topics that only one person really knows |
| **Silo detection** | Departments that collaborate less than would be expected |
| **Departure risk** | Estimated probabilities, with their calibration measured |
| **Reorganization simulator** | Before-and-after comparison of a proposed change |
| **Succession and handover plans** | Suggested successors and a 90-day knowledge transfer plan |
| **Fairness view** | Structural equity by group, never by individual |
| **Works with Claude** | 34 tools for asking questions in plain language |

## See it in action

![Organizational Synapse dashboard](docs/screenshots/dashboard.png)

| | |
|---|---|
| ![Collaboration graph](docs/screenshots/dashboard-graph.png)<br>**Collaboration graph:** size shows how much a person connects others | ![Manager view](docs/screenshots/manager-view.png)<br>**Manager view:** traffic lights, with no raw scores |
| ![Scenario planner](docs/screenshots/scenario-planner.png)<br>**Reorganization scenarios** | ![Team builder](docs/screenshots/team-optimizer.png)<br>**Team builder** |

More screens are in the [gallery](docs/README.md).

## How it works

```mermaid
flowchart LR
    A[Slack · Teams · Jira<br/>GitHub · Confluence] -->|who with whom, when| B[Collaboration<br/>graph]
    B --> C[Risk and health<br/>models]
    C --> D[HR dashboard<br/>and weekly digest]
    C --> E[Manager view<br/>simplified]
```

People without consent are excluded before any calculation. See [Privacy](docs/PRIVACY.md).

## Quick start

You need Docker, Python 3.11+ and Node.js 20+.

```powershell
git clone https://github.com/OctavioPB/HR_Organization_Synapse.git
cd HR_Organization_Synapse
pip install -r requirements.txt
.\demo.ps1                                              # Windows: starts everything
python scripts/seed_dev.py --employees 120 --days 60    # second terminal: sample data
```

On macOS and Linux, use the manual steps in [Setup](docs/SETUP.md).

## Built with

Python · FastAPI · React · Sigma.js · Apache Kafka · Apache Airflow · PostgreSQL · NetworkX · scikit-learn · Claude

## Status and limits

- Working prototype. Slack, Teams, Jira and GitHub are currently fed by synthetic producers.
- **Validated on structure:** on a public network of 986 people, the key-person score tracks the real effect of removing each one closely (rank correlation 0.85).
- **Weak on predicting departures from real data:** 0.81 AUROC on a simulated company, but 0.57 on real e-mail data, where 0.50 is chance. Treat it as a conversation starter, not a prediction.
- The graph neural network did not beat a simpler model, so the simpler model is the default.

All results, including the unfavorable ones, are in [Validation](docs/VALIDATION.md).

## Documentation

| Document | What you will find |
|---|---|
| [Business value](docs/BUSINESS_VALUE.md) | Value, worked example and 90-day pilot |
| [Features](docs/FEATURES.md) | Signals, roles, multi-tenant mode and roadmap |
| [Validation](docs/VALIDATION.md) | How each model was tested, and the results |
| [Setup](docs/SETUP.md) | Installation and service addresses |
| [Architecture](docs/ARCHITECTURE.md) | Components and data flow · [Technical reference](docs/TECHNICAL_REFERENCE.md) |
| [Math model](docs/MATH_MODEL.md) | Every formula as implemented · [Churn model card](docs/MODEL_CARD_CHURN.md) |
| [Privacy](docs/PRIVACY.md) | Safeguards · [Impact assessment (DPIA)](docs/DPIA_THREAT_MODEL.md) |
| [API](docs/API.md) · [MCP server](docs/MCP.md) | Endpoints and use from an AI assistant |
| [Engineering](docs/ENGINEERING.md) | Conventions · [Development](docs/DEVELOPMENT.md) · [Lessons learned](docs/LESSONS_LEARNED.md) |

## License

MIT. See [LICENSE](LICENSE).

---

<div align="center">

**OPB** · *From Pipeline to Decision*

[Octavio Pérez Bravo](https://github.com/OctavioPB) · Data & AI Strategy Architect

</div>
