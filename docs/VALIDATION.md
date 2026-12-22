# Validation and results

> Technical reference for [Organizational Synapse](../README.md).

## Validation & Results

Each model is evaluated against a controlled synthetic dataset with planted ground truth. All numbers below are the **direct output of the test suite** (`tests/validation/`) — not targets or predictions. The suite runs without a database or Kafka: 65 tests in `tests/validation/` (`pytest tests/validation`). Withdrawal-detection results are in [MATH_MODEL.md §4](MATH_MODEL.md#4-interaction-entropy-and-trend).

**Real-network test bed.** Synthetic data shares the models' assumptions, so every model is also checked on the public SNAP email-Eu-core e-mail networks (986 people, 42 departments, 803 days of e-mail). Those tests use nulls built from real data and withdrawals injected into real histories. They overturned two simulated results: a sudden-withdrawal detector with 0.05 % simulated false alarms showed 32–43 % on real data, and was replaced. Run `python scripts/fetch_external_data.py` to enable them. Details: [MATH_MODEL.md §13.1](MATH_MODEL.md#131-real-network-test-bed).

---

### SPOF score — structural identification

**Setup:** 100-employee org, planted archetypes with known structural roles (seed=42). Scoring uses the production `score_all_with_bands()` pipeline: rank-percentile transform, undirected betweenness, and weights fitted to measured removal damage (MATH_MODEL §5). Without event data the uncertainty here is weight jitter only.

| Archetype | n | SPOF score | Rank | Flag | P(critical) |
|---|---|---|---|---|---|
| BRIDGE | 2 | 0.80 / 0.75 | 2 / 3 | critical / critical_uncertain | 1.00 / 0.83 |
| WITHDRAWING | 1 | 0.86 | 1 | critical | 1.00 |
| SOLE_EXPERT | 2 | 0.61 / 0.47 | 8 / 25 | warning / elevated | 0 |
| SILO (max) | 10 | 0.47 | 22 | elevated | 0 |

| Metric | Result | Threshold |
|---|---|---|
| Precision@critical (score ≥ 0.70) | 100% | ≥ 80% |
| Recall — BRIDGE employees | 100% | 100% |
| Recall — WITHDRAWING (score ≥ 0.50) | 100% | 100% |
| SOLE_EXPERT max score | 0.61 | < 0.70 |
| SILO max score | 0.47 | < 0.50 |
| Spearman ρ (5 archetype medians) | 0.800 | ≥ 0.60 |

The second BRIDGE (0.75) is `critical_uncertain`: it clears 0.70 centrally, but only 83% of uncertainty replicates do, below the 90% required for an automatic alert, so it is held for human review. In production the replicates also resample the window's events, which is the larger source of uncertainty (MATH_MODEL §5.2).

The SOLE_EXPERT boundary (max score 0.61, below the 0.70 critical threshold) is a deliberate design property: knowledge depth without cross-department bridging is a different risk signal — scored separately in `graph/knowledge_risk.py`.

---

### SPOF score — what-if structural impact

**Setup:** Each of the 100 employees removed one at a time via `scenario_simulator.apply_operations()`. Damage = avg-path-length increase % + new isolated components × 20.

| Archetype | Mean damage score | SPOF rank | Damage rank |
|---|---|---|---|
| BRIDGE | 1.502 | 2–3 | 1–2 |
| WITHDRAWING | 0.865 | 1 | 3 |
| SOLE_EXPERT | 0.209 | 8 | 5 |
| SILO | 0.102 | 22–35 | 70–95 |
| NORMAL (mean) | −0.035 | 4–100 | — |

| Metric | Result | Threshold |
|---|---|---|
| Spearman ρ — individual (N=100) | **0.565** (v2 weights, directed BC: 0.349) | ≥ 0.30 |
| Spearman ρ — archetype medians (N=5) | 0.900 | ≥ 0.80 |
| Precision@5 | 60% | ≥ 40% |
| BRIDGE damage > SOLE_EXPERT damage | 1.502 > 0.209 | required |
| BRIDGE damage > SILO damage | 1.502 > 0.102 | required |

On the real SNAP email-Eu-core network (every one of 986 people removed in turn), Spearman(SPOF, damage) is **0.85**, up from 0.81 with the v2 weights.
**WITHDRAWING gap (SPOF rank 1, damage rank 3):** the model fires 15 days before departure because it reads the withdrawal signal from the entropy trend, not from current network load. By the time the employee actually leaves, the graph has already partially adapted. This is intended behavior — SPOF is a leading indicator, not a real-time damage meter.

---

### Churn model — graph vs. tabular baseline

**Setup:** 300-employee synthetic org, stratified temporal split (210 train / 90 test, seed=42). Baseline: `LogisticRegression` on 3 tabular features (tenure, degree_out, entropy_trend). Graph model: `GraphMLP` (GraphSAGE-style, node features + mean-aggregated neighbor features) — surrogate for `ChurnGAT` since `torch_geometric` is not installed.

| Metric | LogReg (3 features) | GraphMLP (11+11 features) | Δ |
|---|---|---|---|
| AUROC | 0.722 | 0.616 | −0.106 |
| PR-AUC | 0.414 | 0.334 | −0.080 |
| AP@10 | 0.610 | 0.589 | −0.021 |
| F1 (optimal threshold) | 0.522 | 0.414 | −0.108 |
| Precision (optimal) | 0.414 | 0.500 | +0.086 |
| Recall (optimal) | 0.706 | 0.353 | −0.353 |

**Finding:** at N=300 with 30 training positives, the 3-feature logistic regression outperforms the graph model by 10.6pp AUROC. Individual features (tenure, activity decay, entropy trend) are strong enough that the graph's social-contagion signal is not decisive at this scale. Both models exceed the random floor (AUROC 0.50) and the trivial PR-AUC floor (churn rate = 18.9%). The GNN architecture is expected to show advantage when churn labels cover N > 500 employees across ≥ 3 observation cohorts. Until then: deploy the baseline.

### Churn model — calibrated production model

The deployed model is a logistic regression on **point-in-time** features read from a daily feature log, evaluated on a purged out-of-time fold ([MATH_MODEL §9.1](MATH_MODEL.md#91-calibrated-churn-model-default)). The graph model is a challenger and is adopted only if it beats this one on held-out data.

| Held-out | Forward-simulated org (1,500 people, 30 anchors) | Real e-mail (331 people who stop appearing) |
|---|---|---|
| AUROC | 0.81 | 0.57 |
| Calibration error (ECE) | **0.011** (class-weighted: 0.23) | 0.046: base rate drifted 1.1 % → 5.9 % |
| Brier skill vs. base rate | +0.17 | +0.004 |
| Shuffled labels | AUROC 0.52 | — |

**Finding:** probabilities are calibrated when the departure rate is stable and drift when it isn't. The training DAG logs held-out ECE and warns above 0.05.

### Peer departures, structural equity — false alerts when nothing is happening

| Detector | Null (no real signal) | Old rule | New test | Power |
|---|---|---|---|---|
| Peer departures | Random departures, synthetic org | 2.3 alerts/run | **0.00** | Team losing half its members: 40 % of the rest flagged |
| Peer departures | Random departures, real e-mail | ~23 alerts/run | **10 %** of runs with any alert, median 0 | — |
| Structural equity | Random labels, 120 people | 1.35 flags/run | **0.10** | Degree −40 %: 100 % · betweenness −60 %: 80 % (old rule 0 %) |
| Structural equity | Random labels, real network | 2.5 flags/run | **0.2** | — |

On real e-mail, peer exposure **does not** predict leaving (AUROC 0.566 with it vs 0.560 without). The alert is worded as a handover check-in, not a churn prediction.

---

### Anomaly detection — Isolation Forest

**Setup:** 100 noisy normal employees + 8 injected anomalies (4 archetypes × 2 severity levels), evaluated at oracle contamination (7.4% = 8/108) and production contamination (5%).

| Archetype | Severity | Anomaly score | Rank / 108 | Oracle (7.4%) | Production (5%) |
|---|---|---|---|---|---|
| Activity spike | severe | 1.000 | 1 | detected | detected |
| Sudden dropout | severe | 0.910 | 2 | detected | detected |
| Activity spike | moderate | 0.736 | 3 | detected | detected |
| Sudden dropout | moderate | 0.675 | 4 | detected | detected |
| Entropy collapse | severe | 0.642 | 5 | detected | detected |
| Bridge collapse | severe | 0.626 | 6 | detected | detected |
| Entropy collapse | moderate | 0.413 | 7 | detected | missed |
| Bridge collapse | moderate | 0.376 | 8 | detected | missed |

| Metric | Result | Threshold |
|---|---|---|
| Recall@severe — oracle contamination | 100% | 100% |
| Recall@all — oracle contamination | 100% | ≥ 62.5% |
| Precision — oracle contamination | 100% | ≥ 62.5% |
| Recall@severe — production (5%) | 75% (3/4) | ≥ 50% |
| Severity order: severe score > moderate (all archetypes) | yes | required |
| Spearman ρ — 3 group medians (normal / moderate / severe) | 1.000 | ≥ 0.90 |

Group medians: normal 0.118 · moderate 0.544 · severe 0.776.

**Hardest archetype: bridge collapse** (severe score 0.626, rank 6). The current betweenness and degree values are moderate — the anomaly lives in the 7-day delta features (`betweenness_delta_7d = −0.54`). At production contamination (5%, ~5 flags), entropy-collapse-moderate and bridge-collapse-moderate are missed. Raising contamination to 8% recovers both; the trade-off is more false positives from the normal tail.


**Production path (since November 2026):** alerts no longer come from a fixed 5 % contamination share. Today's profiles get **conformal p-values** against the org's last 8 weeks of logged feature vectors, with Benjamini–Hochberg at 10 % ([MATH_MODEL §8](MATH_MODEL.md#8-anomaly-detection-isolation-forest)).

| Day | Fixed 5 % contamination | Conformal + BH |
|---|---|---|
| Quiet week (100 normal people) | 5.00 alerts | **0.10** alerts |
| 8 planted archetypes | 6 of 8 caught | **8 of 8** caught, 0 false alerts |
