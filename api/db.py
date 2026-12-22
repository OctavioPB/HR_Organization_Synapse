"""Data access functions for the FastAPI layer.

Each function accepts an open psycopg2 connection and returns plain dicts.
This separation keeps routers thin and makes unit testing trivial:
mock these functions instead of mocking psycopg2 internals.
"""

from datetime import date, timedelta
from typing import Any

from graph.edge_weights import weighted_edge_sql


# ─── Helpers ──────────────────────────────────────────────────────────────────


def _fetch_latest_date(conn, table: str, column: str) -> date | None:
    """Return MAX(column) from table, or None when the table is empty."""
    with conn.cursor() as cur:
        cur.execute(f"SELECT MAX({column}) FROM {table}")  # noqa: S608 — internal constants only
        row = cur.fetchone()
    return row["max"] if row and row["max"] else None


def _query_rows(conn, sql: str, params: tuple = ()) -> list[dict]:
    """Execute sql and return all rows as plain dicts."""
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _query_one(conn, sql: str, params: tuple = ()) -> dict | None:
    """Execute sql and return the first row as a plain dict, or None."""
    with conn.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    return dict(row) if row else None


def fetch_latest_snapshot_date(conn) -> date | None:
    """Return the most recent snapshot_date in graph_snapshots, or None."""
    return _fetch_latest_date(conn, "graph_snapshots", "snapshot_date")


# ─── Graph ────────────────────────────────────────────────────────────────────


def fetch_graph_nodes(snapshot_date: date, conn) -> list[dict]:
    """Return node metrics for all employees in graph_snapshots on snapshot_date.

    Joins with employees to include name and department.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                gs.employee_id::text,
                e.name,
                e.department,
                gs.betweenness,
                gs.degree_in,
                gs.degree_out,
                gs.clustering,
                gs.community_id
            FROM graph_snapshots gs
            JOIN employees e ON gs.employee_id = e.id AND e.consent = true
            WHERE gs.snapshot_date = %s
            ORDER BY gs.betweenness DESC NULLS LAST
            """,
            (snapshot_date,),
        )
        return [dict(r) for r in cur.fetchall()]


def fetch_graph_edges(snapshot_date: date, window_days: int, conn) -> list[dict]:
    """Return aggregated directed edges for the rolling window ending at snapshot_date."""
    end_ts = f"{snapshot_date} 23:59:59+00"
    start_ts = (snapshot_date - timedelta(days=window_days)).isoformat()
    with conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT
                re.source_id::text AS source,
                re.target_id::text AS target,
                SUM({weighted_edge_sql("re")}) AS weight
            FROM raw_events re
            -- Same population as the graph builder: people who opted out or left
            -- must not appear, not even as an anonymous edge endpoint.
            JOIN employees es ON re.source_id = es.id AND es.consent = true AND es.active = true
            JOIN employees et ON re.target_id = et.id AND et.consent = true AND et.active = true
            WHERE re.ts BETWEEN %s::timestamptz AND %s::timestamptz
            GROUP BY re.source_id, re.target_id
            ORDER BY weight DESC
            """,
            (start_ts, end_ts),
        )
        return [dict(r) for r in cur.fetchall()]


def fetch_ego_network(
    employee_id: str,
    snapshot_date: date,
    window_days: int,
    conn,
) -> dict[str, Any]:
    """Return the 2-hop ego-network centred on employee_id.

    Returns dict with keys: node, neighbors, edges.
    Raises KeyError if the employee has no snapshot on snapshot_date.
    """
    # Node metrics
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                gs.employee_id::text,
                e.name,
                e.department,
                gs.betweenness,
                gs.degree_in,
                gs.degree_out,
                gs.clustering,
                gs.community_id,
                rs.spof_score,
                rs.flag,
                rs.scored_at::date AS risk_scored_at
            FROM graph_snapshots gs
            JOIN employees e ON gs.employee_id = e.id AND e.consent = true
            -- Latest SPOF score on or before the snapshot date (NULLs if never scored).
            LEFT JOIN LATERAL (
                SELECT r.spof_score, r.flag, r.scored_at
                FROM risk_scores r
                WHERE r.employee_id = gs.employee_id
                  AND r.scored_at::date <= %s
                ORDER BY r.scored_at DESC
                LIMIT 1
            ) rs ON TRUE
            WHERE gs.snapshot_date = %s
              AND gs.employee_id = %s::uuid
            """,
            (snapshot_date, snapshot_date, employee_id),
        )
        node_row = cur.fetchone()

    if not node_row:
        return {}

    node = dict(node_row)

    # 1-hop neighbours: all employees who interacted with this one
    end_ts = f"{snapshot_date} 23:59:59+00"
    start_ts = (snapshot_date - timedelta(days=window_days)).isoformat()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT DISTINCT
                CASE WHEN re.source_id::text = %s THEN re.target_id ELSE re.source_id END AS neighbor_id
            FROM raw_events re
            JOIN employees es ON re.source_id = es.id AND es.consent = true AND es.active = true
            JOIN employees et ON re.target_id = et.id AND et.consent = true AND et.active = true
            WHERE re.ts BETWEEN %s::timestamptz AND %s::timestamptz
              AND (re.source_id::text = %s OR re.target_id::text = %s)
            """,
            (employee_id, start_ts, end_ts, employee_id, employee_id),
        )
        neighbor_ids = [str(r["neighbor_id"]) for r in cur.fetchall()]

    # Neighbour metrics from snapshot
    if neighbor_ids:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    gs.employee_id::text,
                    e.name,
                    e.department,
                    gs.betweenness,
                    gs.degree_in,
                    gs.degree_out,
                    gs.clustering,
                    gs.community_id,
                    rs.spof_score,
                    rs.flag,
                    rs.scored_at::date AS risk_scored_at
                FROM graph_snapshots gs
                JOIN employees e ON gs.employee_id = e.id AND e.consent = true
                -- Same lookup as the centre node, so every node in the ego
                -- chart is colored from the same scoring run (NULLs if unscored).
                LEFT JOIN LATERAL (
                    SELECT r.spof_score, r.flag, r.scored_at
                    FROM risk_scores r
                    WHERE r.employee_id = gs.employee_id
                      AND r.scored_at::date <= %s
                    ORDER BY r.scored_at DESC
                    LIMIT 1
                ) rs ON TRUE
                WHERE gs.snapshot_date = %s
                  AND gs.employee_id = ANY(%s::uuid[])
                """,
                (snapshot_date, snapshot_date, neighbor_ids),
            )
            neighbors = [dict(r) for r in cur.fetchall()]
    else:
        neighbors = []

    # Edges within the ego-network (node + 1-hop neighbors)
    all_ids = [employee_id] + neighbor_ids
    with conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT
                re.source_id::text AS source,
                re.target_id::text AS target,
                SUM({weighted_edge_sql("re")}) AS weight
            FROM raw_events re
            JOIN employees es ON re.source_id = es.id AND es.consent = true AND es.active = true
            JOIN employees et ON re.target_id = et.id AND et.consent = true AND et.active = true
            WHERE re.ts BETWEEN %s::timestamptz AND %s::timestamptz
              AND re.source_id = ANY(%s::uuid[])
              AND re.target_id = ANY(%s::uuid[])
            GROUP BY re.source_id, re.target_id
            """,
            (start_ts, end_ts, all_ids, all_ids),
        )
        edges = [dict(r) for r in cur.fetchall()]

    return {"node": node, "neighbors": neighbors, "edges": edges}


def fetch_communities(snapshot_date: date, conn) -> list[dict]:
    """Return community summaries with members, departments, and silo flag."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                gs.community_id,
                gs.employee_id::text,
                e.department
            FROM graph_snapshots gs
            JOIN employees e ON gs.employee_id = e.id
            WHERE gs.snapshot_date = %s
              AND gs.community_id IS NOT NULL
            ORDER BY gs.community_id
            """,
            (snapshot_date,),
        )
        rows = cur.fetchall()

    # Group by community
    from collections import defaultdict

    comm_members: dict[int, list[str]] = defaultdict(list)
    comm_depts: dict[int, set[str]] = defaultdict(set)
    for r in rows:
        comm_members[r["community_id"]].append(r["employee_id"])
        comm_depts[r["community_id"]].add(r["department"])

    # Check which communities have active silo alerts
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT DISTINCT (affected_entities->>'community_id')::int AS community_id
            FROM alerts
            WHERE type = 'silo'
              AND resolved = false
              AND fired_at > NOW() - INTERVAL '7 days'
            """
        )
        silo_comm_ids = {r["community_id"] for r in cur.fetchall()}

    return [
        {
            "community_id": cid,
            "member_count": len(members),
            "members": members,
            "departments": sorted(comm_depts[cid]),
            "is_silo": cid in silo_comm_ids,
        }
        for cid, members in sorted(comm_members.items())
    ]


# ─── Risk ─────────────────────────────────────────────────────────────────────


def fetch_risk_scores(
    snapshot_date: date,
    top: int,
    conn,
) -> list[dict]:
    """Return top-N employees by SPOF score for the given snapshot date."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                rs.employee_id::text,
                e.name,
                e.department,
                rs.spof_score,
                rs.entropy_trend,
                rs.flag,
                rs.scored_at::date AS scored_at
            FROM risk_scores rs
            JOIN employees e ON rs.employee_id = e.id
            WHERE rs.scored_at::date = %s
            ORDER BY rs.spof_score DESC
            LIMIT %s
            """,
            (snapshot_date, top),
        )
        return [dict(r) for r in cur.fetchall()]


def fetch_critical_nodes(threshold: float, conn) -> list[dict]:
    """Return employees with spof_score >= threshold from the most recent scoring run."""
    with conn.cursor() as cur:
        cur.execute(
            """
            WITH latest AS (
                SELECT MAX(scored_at::date) AS d FROM risk_scores
            )
            SELECT
                rs.employee_id::text,
                e.name,
                e.department,
                rs.spof_score,
                rs.entropy_trend,
                rs.flag,
                rs.scored_at::date AS scored_at
            FROM risk_scores rs
            JOIN employees e ON rs.employee_id = e.id
            JOIN latest ON rs.scored_at::date = latest.d
            WHERE rs.spof_score >= %s
            ORDER BY rs.spof_score DESC
            """,
            (threshold,),
        )
        return [dict(r) for r in cur.fetchall()]


def fetch_employee_risk_history(
    employee_id: str,
    days: int,
    conn,
) -> list[dict]:
    """Return SPOF score history for one employee over the last N days."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                rs.scored_at::date AS scored_at,
                rs.spof_score,
                rs.entropy_trend,
                rs.flag
            FROM risk_scores rs
            WHERE rs.employee_id = %s::uuid
              AND rs.scored_at >= NOW() - (%s || ' days')::interval
            ORDER BY rs.scored_at
            """,
            (employee_id, days),
        )
        return [dict(r) for r in cur.fetchall()]


# ─── Alerts ───────────────────────────────────────────────────────────────────


def fetch_silo_alerts(conn) -> list[dict]:
    """Return unresolved silo alerts, most recent first."""
    return _query_rows(
        conn,
        """
        SELECT
            id::text,
            fired_at,
            type,
            severity,
            affected_entities,
            details,
            resolved
        FROM alerts
        WHERE type = 'silo'
          AND resolved = false
        ORDER BY fired_at DESC
        LIMIT 100
        """,
    )


def fetch_entropy_alerts(conn) -> list[dict]:
    """Return unresolved withdrawing / connectivity_anomaly alerts."""
    return _query_rows(
        conn,
        """
        SELECT
            id::text,
            fired_at,
            type,
            severity,
            affected_entities,
            details,
            resolved
        FROM alerts
        WHERE type IN ('withdrawing', 'sudden_withdrawal', 'connectivity_anomaly', 'spof_critical')
          AND resolved = false
        ORDER BY fired_at DESC
        LIMIT 200
        """,
    )


def fetch_alert_history(days: int, conn) -> list[dict]:
    """Return all alerts fired within the last N days."""
    return _query_rows(
        conn,
        """
        SELECT
            id::text,
            fired_at,
            type,
            severity,
            affected_entities,
            details,
            resolved,
            resolved_at
        FROM alerts
        WHERE fired_at >= NOW() - (%s || ' days')::interval
        ORDER BY fired_at DESC
        LIMIT 1000
        """,
        (days,),
    )


def fetch_silo_members(alert_id: str, conn) -> list[dict]:
    """Return employee records for every member of a silo alert.

    Joins the alert's member_ids (stored in affected_entities) with employees,
    the most recent graph_snapshots row, and the most recent risk_scores row.
    Falls back to a department-based lookup when member_ids is absent (legacy rows).
    """
    with conn.cursor() as cur:
        # Read the alert and extract member_ids + departments for fallback
        cur.execute(
            """
            SELECT affected_entities
            FROM alerts
            WHERE id = %s::uuid AND type = 'silo'
            """,
            (alert_id,),
        )
        row = cur.fetchone()
        if row is None:
            return []

        entities = row["affected_entities"] or {}
        member_ids: list[str] | None = entities.get("member_ids")

        if member_ids:
            cur.execute(
                """
                WITH latest_snap AS (
                    SELECT DISTINCT ON (employee_id)
                        employee_id,
                        betweenness,
                        degree_in,
                        degree_out,
                        clustering
                    FROM graph_snapshots
                    ORDER BY employee_id, snapshot_date DESC
                ),
                latest_risk AS (
                    SELECT DISTINCT ON (employee_id)
                        employee_id,
                        spof_score
                    FROM risk_scores
                    ORDER BY employee_id, scored_at DESC
                )
                SELECT
                    e.id::text           AS employee_id,
                    e.name,
                    e.department,
                    e.role,
                    COALESCE(s.betweenness, 0)  AS betweenness,
                    COALESCE(s.degree_in,  0)   AS degree_in,
                    COALESCE(s.degree_out, 0)   AS degree_out,
                    COALESCE(r.spof_score, 0)   AS spof_score
                FROM employees e
                LEFT JOIN latest_snap s ON s.employee_id = e.id
                LEFT JOIN latest_risk r ON r.employee_id = e.id
                WHERE e.id = ANY(%s::uuid[])
                ORDER BY COALESCE(r.spof_score, 0) DESC
                """,
                (member_ids,),
            )
        else:
            # Fallback: query all employees in the alert's departments
            departments: list[str] = entities.get("departments", [])
            cur.execute(
                """
                WITH latest_snap AS (
                    SELECT DISTINCT ON (employee_id)
                        employee_id,
                        betweenness,
                        degree_in,
                        degree_out,
                        clustering
                    FROM graph_snapshots
                    ORDER BY employee_id, snapshot_date DESC
                ),
                latest_risk AS (
                    SELECT DISTINCT ON (employee_id)
                        employee_id,
                        spof_score
                    FROM risk_scores
                    ORDER BY employee_id, scored_at DESC
                )
                SELECT
                    e.id::text           AS employee_id,
                    e.name,
                    e.department,
                    e.role,
                    COALESCE(s.betweenness, 0)  AS betweenness,
                    COALESCE(s.degree_in,  0)   AS degree_in,
                    COALESCE(s.degree_out, 0)   AS degree_out,
                    COALESCE(r.spof_score, 0)   AS spof_score
                FROM employees e
                LEFT JOIN latest_snap s ON s.employee_id = e.id
                LEFT JOIN latest_risk r ON r.employee_id = e.id
                WHERE e.department = ANY(%s)
                ORDER BY COALESCE(r.spof_score, 0) DESC
                """,
                (departments,),
            )

        return [dict(r) for r in cur.fetchall()]


# ─── Churn risk ───────────────────────────────────────────────────────────────


def fetch_churn_scores(
    scored_at: date,
    top: int,
    min_prob: float,
    conn,
) -> list[dict]:
    """Return churn scores for the given scored_at date.

    Args:
        scored_at: Date to query.
        top: Maximum number of rows to return.
        min_prob: Only return rows where churn_prob >= min_prob.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                cs.employee_id::text,
                e.name,
                e.department,
                cs.churn_prob,
                cs.risk_tier,
                cs.model_version,
                cs.peer_churn_rate,
                cs.peer_contagion_risk,
                cs.influence_neighbors,
                cs.scored_at
            FROM churn_scores cs
            JOIN employees e ON cs.employee_id = e.id
            WHERE cs.scored_at = %s
              AND cs.churn_prob >= %s
            ORDER BY cs.churn_prob DESC
            LIMIT %s
            """,
            (scored_at, min_prob, top),
        )
        return [dict(r) for r in cur.fetchall()]


def fetch_latest_churn_date(conn) -> date | None:
    """Return the most recent scored_at date in churn_scores, or None."""
    return _fetch_latest_date(conn, "churn_scores", "scored_at")


# ─── Temporal graph analysis ──────────────────────────────────────────────────


def fetch_temporal_flow(
    employee_id: str,
    weeks: int,
    conn,
) -> list[dict]:
    """Return weekly graph metric time series for one employee.

    Args:
        employee_id: UUID string.
        weeks: Number of most-recent weekly snapshots to return.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                gs.snapshot_date,
                gs.betweenness,
                gs.degree_in,
                gs.degree_out,
                gs.clustering,
                gs.community_id
            FROM graph_snapshots gs
            WHERE gs.employee_id = %s::uuid
            ORDER BY gs.snapshot_date DESC
            LIMIT %s
            """,
            (employee_id, weeks),
        )
        rows = [dict(r) for r in cur.fetchall()]
    rows.reverse()  # oldest first
    return rows


def fetch_employee_temporal_meta(employee_id: str, conn) -> dict | None:
    """Return name and department for one employee."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT name, department FROM employees WHERE id = %s::uuid",
            (employee_id,),
        )
        row = cur.fetchone()
    return dict(row) if row else None


def fetch_temporal_anomaly_scores(
    scored_at: date,
    top: int,
    min_score: float,
    conn,
) -> list[dict]:
    """Return temporal anomaly scores for a given scoring date.

    Args:
        scored_at: Date of the scoring run.
        top: Maximum rows to return.
        min_score: Only return employees with anomaly_score >= min_score.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                ta.employee_id::text,
                e.name,
                e.department,
                ta.anomaly_score,
                ta.anomaly_tier,
                ta.reconstruction_error,
                ta.trend_slope,
                ta.model_version,
                ta.scored_at
            FROM temporal_anomaly_scores ta
            JOIN employees e ON ta.employee_id = e.id
            WHERE ta.scored_at = %s
              AND ta.anomaly_score >= %s
            ORDER BY ta.anomaly_score DESC
            LIMIT %s
            """,
            (scored_at, min_score, top),
        )
        return [dict(r) for r in cur.fetchall()]


def fetch_latest_temporal_anomaly_date(conn) -> date | None:
    """Return the most recent scored_at in temporal_anomaly_scores, or None."""
    return _fetch_latest_date(conn, "temporal_anomaly_scores", "scored_at")


def fetch_employee_churn_history(employee_id: str, conn) -> list[dict]:
    """Return full churn score history for one employee, most recent first."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                cs.employee_id::text,
                e.name,
                e.department,
                cs.churn_prob,
                cs.risk_tier,
                cs.model_version,
                cs.scored_at
            FROM churn_scores cs
            JOIN employees e ON cs.employee_id = e.id
            WHERE cs.employee_id = %s::uuid
            ORDER BY cs.scored_at DESC
            LIMIT 90
            """,
            (employee_id,),
        )
        return [dict(r) for r in cur.fetchall()]


# ─── Succession planning ──────────────────────────────────────────────────────


def fetch_latest_succession_date(conn) -> date | None:
    """Return the most recent computed_at in succession_recommendations, or None."""
    return _fetch_latest_date(conn, "succession_recommendations", "computed_at")


def fetch_succession_recommendations(
    computed_at: date,
    top_spof: int,
    min_spof_score: float,
    conn,
) -> list[dict]:
    """Return succession recommendations for the given date.

    Groups candidates under their source employee. Returns at most top_spof
    source employees ordered by spof_score descending.

    Args:
        computed_at: Date of the succession computation run.
        top_spof: Maximum number of source (SPOF) employees to return.
        min_spof_score: Only include sources with spof_score >= this value.
    """
    with conn.cursor() as cur:
        # Top SPOF sources for this computed_at date
        cur.execute(
            """
            SELECT DISTINCT
                sr.source_employee_id::text,
                es.name          AS source_name,
                es.department    AS source_department,
                rs.spof_score
            FROM succession_recommendations sr
            JOIN employees es ON sr.source_employee_id = es.id
            LEFT JOIN LATERAL (
                SELECT spof_score
                FROM risk_scores
                WHERE employee_id = sr.source_employee_id
                  AND scored_at::date <= sr.computed_at
                ORDER BY scored_at DESC
                LIMIT 1
            ) rs ON true
            WHERE sr.computed_at = %s
              AND COALESCE(rs.spof_score, 0) >= %s
            ORDER BY rs.spof_score DESC NULLS LAST
            LIMIT %s
            """,
            (computed_at, min_spof_score, top_spof),
        )
        sources = [dict(r) for r in cur.fetchall()]

    if not sources:
        return []

    source_ids = [s["source_employee_id"] for s in sources]

    # Candidates for all sources in one query
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                sr.source_employee_id::text,
                sr.candidate_employee_id::text,
                ec.name          AS candidate_name,
                ec.department    AS candidate_department,
                sr.compatibility_score,
                sr.structural_overlap,
                sr.clustering_score,
                sr.domain_overlap,
                sr.rank
            FROM succession_recommendations sr
            JOIN employees ec ON sr.candidate_employee_id = ec.id
            WHERE sr.computed_at = %s
              AND sr.source_employee_id = ANY(%s::uuid[])
            ORDER BY sr.source_employee_id, sr.rank
            """,
            (computed_at, source_ids),
        )
        candidate_rows = cur.fetchall()

    # Group candidates under each source
    from collections import defaultdict

    candidates_by_source: dict[str, list[dict]] = defaultdict(list)
    for r in candidate_rows:
        candidates_by_source[r["source_employee_id"]].append(dict(r))

    return [
        {
            **s,
            "candidates": candidates_by_source.get(s["source_employee_id"], []),
        }
        for s in sources
    ]


def fetch_employee_succession(employee_id: str, conn) -> dict | None:
    """Return the most recent succession plan for one SPOF source employee.

    Returns None if no succession data exists for this employee.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT MAX(computed_at) AS latest
            FROM succession_recommendations
            WHERE source_employee_id = %s::uuid
            """,
            (employee_id,),
        )
        row = cur.fetchone()
    if not row or not row["latest"]:
        return None

    computed_at = row["latest"]

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT name, department FROM employees WHERE id = %s::uuid
            """,
            (employee_id,),
        )
        emp = cur.fetchone()
    if not emp:
        return None

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                sr.candidate_employee_id::text,
                ec.name          AS candidate_name,
                ec.department    AS candidate_department,
                sr.compatibility_score,
                sr.structural_overlap,
                sr.clustering_score,
                sr.domain_overlap,
                sr.rank
            FROM succession_recommendations sr
            JOIN employees ec ON sr.candidate_employee_id = ec.id
            WHERE sr.source_employee_id = %s::uuid
              AND sr.computed_at = %s
            ORDER BY sr.rank
            """,
            (employee_id, computed_at),
        )
        candidates = [dict(r) for r in cur.fetchall()]

    # Fetch most recent SPOF score
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT spof_score FROM risk_scores
            WHERE employee_id = %s::uuid
              AND scored_at::date <= %s
            ORDER BY scored_at DESC
            LIMIT 1
            """,
            (employee_id, computed_at),
        )
        spof_row = cur.fetchone()

    return {
        "source_employee_id": employee_id,
        "source_name": emp["name"],
        "source_department": emp["department"],
        "spof_score": float(spof_row["spof_score"]) if spof_row else 0.0,
        "computed_at": computed_at,
        "candidates": candidates,
    }


# ─── Knowledge risk ───────────────────────────────────────────────────────────


def fetch_knowledge_scores(
    computed_at: date,
    top: int,
    min_score: float,
    conn,
) -> list[dict]:
    """Return knowledge risk scores for the given computed_at date.

    Args:
        computed_at: Date of the scoring run.
        top: Maximum rows to return.
        min_score: Only return employees with knowledge_score >= min_score.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                kr.employee_id::text,
                e.name,
                e.department,
                kr.knowledge_score,
                kr.sole_expert_count,
                kr.domain_count,
                kr.doc_count,
                kr.enhanced_spof_score,
                kr.impacted_departments,
                kr.computed_at
            FROM knowledge_risk_scores kr
            JOIN employees e ON kr.employee_id = e.id
            WHERE kr.computed_at = %s
              AND kr.knowledge_score >= %s
            ORDER BY kr.knowledge_score DESC
            LIMIT %s
            """,
            (computed_at, min_score, top),
        )
        rows = []
        for r in cur.fetchall():
            d = dict(r)
            # impacted_departments is JSONB → already a list from psycopg2
            if isinstance(d["impacted_departments"], str):
                import json

                d["impacted_departments"] = json.loads(d["impacted_departments"])
            d["impacted_departments"] = d["impacted_departments"] or []
            rows.append(d)
        return rows


def fetch_latest_knowledge_date(conn) -> date | None:
    """Return the most recent computed_at in knowledge_risk_scores, or None."""
    return _fetch_latest_date(conn, "knowledge_risk_scores", "computed_at")


def fetch_knowledge_domains(conn) -> list[dict]:
    """Return all knowledge domains with contributor counts and sole-expert info.

    For each domain, checks whether there is exactly one contributor
    (sole expert) and returns that employee's id and name.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            WITH latest AS (
                SELECT employee_id, domain, doc_count, is_sole_expert,
                       ROW_NUMBER() OVER (
                           PARTITION BY employee_id, domain
                           ORDER BY computed_at DESC
                       ) AS rn
                FROM employee_knowledge
            ),
            latest_ek AS (
                SELECT employee_id, domain, doc_count, is_sole_expert
                FROM latest WHERE rn = 1
            ),
            domain_stats AS (
                SELECT
                    domain,
                    SUM(doc_count)            AS total_docs,
                    COUNT(DISTINCT employee_id) AS contributor_count
                FROM latest_ek
                WHERE doc_count > 0
                GROUP BY domain
            ),
            sole_experts AS (
                SELECT ek.domain, ek.employee_id::text, e.name
                FROM latest_ek ek
                JOIN employees e ON ek.employee_id = e.id
                WHERE ek.is_sole_expert = true
            )
            SELECT
                ds.domain,
                ds.total_docs,
                ds.contributor_count,
                se.employee_id AS sole_expert_id,
                se.name        AS sole_expert_name
            FROM domain_stats ds
            LEFT JOIN sole_experts se ON ds.domain = se.domain
            ORDER BY ds.total_docs DESC
            """
        )
        return [dict(r) for r in cur.fetchall()]


def fetch_employee_knowledge_profile(employee_id: str, conn) -> dict | None:
    """Return the most recent knowledge profile for one employee.

    Returns None if no knowledge risk record exists.
    """
    with conn.cursor() as cur:
        # Summary row
        cur.execute(
            """
            SELECT
                kr.employee_id::text,
                e.name,
                e.department,
                kr.knowledge_score,
                kr.sole_expert_count,
                kr.domain_count,
                kr.doc_count,
                kr.enhanced_spof_score,
                kr.computed_at
            FROM knowledge_risk_scores kr
            JOIN employees e ON kr.employee_id = e.id
            WHERE kr.employee_id = %s::uuid
            ORDER BY kr.computed_at DESC
            LIMIT 1
            """,
            (employee_id,),
        )
        summary = cur.fetchone()
    if not summary:
        return None

    profile = dict(summary)

    # Per-domain detail from employee_knowledge
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT domain, doc_count, is_sole_expert, expertise_score
            FROM employee_knowledge
            WHERE employee_id = %s::uuid
              AND computed_at = %s
            ORDER BY expertise_score DESC
            """,
            (employee_id, profile["computed_at"]),
        )
        profile["domains"] = [dict(r) for r in cur.fetchall()]

    return profile


# ─── Org Health Score (F9) ────────────────────────────────────────────────────


def fetch_latest_org_health(conn) -> dict | None:
    """Return the most recent org health score row, or None if none computed yet."""
    return _query_one(
        conn,
        """
        SELECT computed_at, score, tier, silo_count, avg_spof_score,
               avg_entropy_trend, wcc_count, node_count, component_scores
        FROM org_health_scores
        ORDER BY computed_at DESC
        LIMIT 1
        """,
    )


def fetch_org_health_trend(weeks: int, conn) -> list[dict]:
    """Return up to *weeks* health score rows, ordered oldest-first."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT computed_at, score, tier, silo_count, avg_spof_score,
                   avg_entropy_trend, wcc_count, node_count
            FROM org_health_scores
            ORDER BY computed_at DESC
            LIMIT %s
            """,
            (weeks,),
        )
        rows = [dict(r) for r in cur.fetchall()]
    return list(reversed(rows))  # chronological order


def persist_org_health(data: dict, conn) -> None:
    """Upsert an org health score row (ON CONFLICT computed_at DO UPDATE)."""
    import json

    component_scores = data.get("component_scores", {})
    if not isinstance(component_scores, str):
        component_scores = json.dumps(component_scores)

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO org_health_scores
                (computed_at, score, tier, silo_count, avg_spof_score,
                 avg_entropy_trend, wcc_count, node_count, component_scores)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (computed_at) DO UPDATE
                SET score             = EXCLUDED.score,
                    tier              = EXCLUDED.tier,
                    silo_count        = EXCLUDED.silo_count,
                    avg_spof_score    = EXCLUDED.avg_spof_score,
                    avg_entropy_trend = EXCLUDED.avg_entropy_trend,
                    wcc_count         = EXCLUDED.wcc_count,
                    node_count        = EXCLUDED.node_count,
                    component_scores  = EXCLUDED.component_scores
            """,
            (
                data["computed_at"],
                data["score"],
                data["tier"],
                data["silo_count"],
                data["avg_spof_score"],
                data.get("avg_entropy_trend"),
                data["wcc_count"],
                data["node_count"],
                component_scores,
            ),
        )


# ─── Compliance (F8) ──────────────────────────────────────────────────────────


def fetch_purge_history(limit: int, conn) -> list[dict]:
    """Return recent data retention purge runs, most-recent first."""
    return _query_rows(
        conn,
        """
        SELECT purged_at, table_name, rows_deleted, cutoff_date, triggered_by, status
        FROM data_retention_purges
        ORDER BY purged_at DESC
        LIMIT %s
        """,
        (limit,),
    )
