# Privacy and compliance

> Technical reference for [Organizational Synapse](../README.md).

## Privacy & compliance

- **Metadata only.** No message content, email bodies, or file contents are ever ingested — only `{who} → {whom}`, `{channel}`, `{timestamp}`.
- **Consent-gated.** `employees.consent = false` excludes an employee from graph computation and from the dashboard graph at the SQL level, including as an edge endpoint ([`test_graph_api_consent.py`](../tests/unit/test_graph_api_consent.py)).
- **Aggregate-only DEI.** The equity analytics module produces group-level centrality distributions. No individual demographic attributes are accessible via any API endpoint.
- **Manager view abstraction.** The My Team page shows traffic lights, not numeric scores. Role-scoped API keys are designed but not yet enforced on data routes, so today the API itself must sit behind an authenticating gateway; see [ARCHITECTURE §4](ARCHITECTURE.md#4-multi-tenancy-and-access-control).
- **GDPR Article 20.** `GET /compliance/data-export/{id}` returns a complete personal data package.
- **Retention.** `raw_events` purged after 90 days; `graph_snapshots` after 365 days.
- **DPIA.** [`DPIA_THREAT_MODEL.md`](DPIA_THREAT_MODEL.md) documents the full GDPR Art. 35 Data Protection Impact Assessment: data inventory, 15 identified threats (re-identification, misuse vectors, technical exploitation, model-specific harms), risk matrix, and controls map. Required reading before production deployment.
