"""Graph API queries must exclude people who withdrew consent or left.

The graph builder drops them before any computation; the API's edge queries
read raw_events directly, so they need the same filter or the IDs and
interaction volumes of opted-out people leak as edge endpoints.
"""

from __future__ import annotations

import re
from datetime import date
from unittest.mock import MagicMock

from api import db


def _capturing_conn(fetchone=None):
    cur = MagicMock()
    cur.__enter__ = lambda s: cur
    cur.__exit__ = MagicMock(return_value=False)
    cur.fetchall.return_value = []
    cur.fetchone.return_value = fetchone
    conn = MagicMock()
    conn.cursor.return_value = cur
    return conn, cur


def _sql(cur) -> list[str]:
    return [re.sub(r"\s+", " ", c.args[0]) for c in cur.execute.call_args_list]


def _filters_both_endpoints(sql: str) -> bool:
    return all(f"{a}.consent = true" in sql and f"{a}.active = true" in sql for a in ("es", "et"))


def test_snapshot_edges_filter_consent_and_active():
    conn, cur = _capturing_conn()
    db.fetch_graph_edges(date(2026, 6, 25), 30, conn)
    (sql,) = _sql(cur)
    assert _filters_both_endpoints(sql)


def test_snapshot_nodes_filter_consent():
    conn, cur = _capturing_conn()
    db.fetch_graph_nodes(date(2026, 6, 25), conn)
    assert "e.consent = true" in _sql(cur)[0]


def test_every_raw_events_query_in_ego_network_filters_consent():
    conn, cur = _capturing_conn(fetchone={"employee_id": "a"})
    cur.fetchall.side_effect = [[{"neighbor_id": "b"}], [], []]
    db.fetch_ego_network("a", date(2026, 6, 25), 30, conn)
    statements = _sql(cur)
    raw = [s for s in statements if "FROM raw_events" in s]
    assert len(raw) == 2
    assert all(_filters_both_endpoints(s) for s in raw)
    snap = [s for s in statements if "FROM graph_snapshots" in s]
    assert snap and all("e.consent = true" in s for s in snap)
