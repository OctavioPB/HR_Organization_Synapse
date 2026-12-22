"""Cross-DAG sensors must target a run that exists.

An ExternalTaskSensor without execution_date_fn waits for an upstream run
with its own logical date. With different schedules that run never exists,
so the sensor times out every time. These tests need no Airflow install.
"""

from __future__ import annotations

import ast
from datetime import UTC, datetime
from pathlib import Path

import pytest

pytest.importorskip("croniter")

from etl.schedule import (  # noqa: E402
    GRAPH_BUILDER_CRON,
    KNOWLEDGE_INGEST_CRON,
    ORG_HEALTH_CRON,
    latest_run_of,
    upstream_logical_date,
)

DAGS = Path(__file__).resolve().parents[2] / "etl" / "dags"


def _utc(*args) -> datetime:
    return datetime(*args, tzinfo=UTC)


def test_weekly_downstream_targets_same_days_daily_build():
    # succession_dag starts Sunday 2026-06-28 04:00. The graph build that ran at
    # 02:00 that day carries logical date Saturday 02:00.
    assert upstream_logical_date(GRAPH_BUILDER_CRON, _utc(2026, 6, 28, 4, 0)) == _utc(2026, 6, 27, 2, 0)


def test_upstream_starting_at_the_same_instant_counts():
    # temporal_gnn_score and graph_builder_dag both start at 02:00.
    assert upstream_logical_date(GRAPH_BUILDER_CRON, _utc(2026, 6, 28, 2, 0)) == _utc(2026, 6, 27, 2, 0)


def test_daily_downstream_after_daily_ingest():
    # knowledge_score starts 01:00 and waits for the 00:30 ingest of the same night.
    assert upstream_logical_date(KNOWLEDGE_INGEST_CRON, _utc(2026, 6, 28, 1, 0)) == _utc(2026, 6, 27, 0, 30)


def test_sunday_digest_targets_that_weeks_monday_health_run():
    # weekly_digest_dag starts Sunday 2026-06-28 23:00. The latest org-health run
    # started Monday 2026-06-22 06:00 and carries logical date Monday 2026-06-15.
    assert upstream_logical_date(ORG_HEALTH_CRON, _utc(2026, 6, 28, 23, 0)) == _utc(2026, 6, 15, 6, 0)


def test_execution_date_fn_uses_data_interval_end():
    fn = latest_run_of(GRAPH_BUILDER_CRON)
    got = fn(_utc(2026, 6, 21, 4, 0), data_interval_end=_utc(2026, 6, 28, 4, 0))
    assert got == _utc(2026, 6, 27, 2, 0)


def _sensor_calls(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "ExternalTaskSensor":
            yield node


def _str_kwarg(call: ast.Call, name: str) -> str | None:
    for k in call.keywords:
        if k.arg == name and isinstance(k.value, ast.Constant):
            return k.value.value
    return None


def _tasks_by_dag() -> dict[str, set[str]]:
    """Task ids per dag_id, read statically: explicit task_id=… plus @task function names."""
    out: dict[str, set[str]] = {}
    for path in DAGS.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            dag_id = None
            if isinstance(node, ast.FunctionDef):  # @dag(dag_id=…) def …
                for dec in node.decorator_list:
                    if isinstance(dec, ast.Call) and getattr(dec.func, "id", None) == "dag":
                        dag_id = _str_kwarg(dec, "dag_id")
            elif isinstance(node, ast.With):  # with DAG(dag_id=…):
                for item in node.items:
                    ctx = item.context_expr
                    if isinstance(ctx, ast.Call) and getattr(ctx.func, "id", None) == "DAG":
                        dag_id = _str_kwarg(ctx, "dag_id")
            if not dag_id:
                continue
            tasks = out.setdefault(dag_id, set())
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call) and (tid := _str_kwarg(sub, "task_id")):
                    tasks.add(tid)
                if isinstance(sub, ast.FunctionDef) and any(
                    getattr(getattr(d, "func", d), "id", None) == "task" for d in sub.decorator_list
                ):
                    tasks.add(sub.name)
    return out


def test_every_sensor_targets_a_task_that_exists():
    tasks = _tasks_by_dag()
    for path in sorted(DAGS.glob("*.py")):
        for call in _sensor_calls(ast.parse(path.read_text(encoding="utf-8"))):
            dag_id = _str_kwarg(call, "external_dag_id")
            task_id = _str_kwarg(call, "external_task_id")
            assert dag_id in tasks, f"{path.name}:{call.lineno} unknown DAG {dag_id!r}"
            assert task_id in tasks[dag_id], (
                f"{path.name}:{call.lineno} {dag_id} has no task {task_id!r}; it has {sorted(tasks[dag_id])}"
            )


@pytest.mark.parametrize("path", sorted(DAGS.glob("*.py")), ids=lambda p: p.name)
def test_every_external_task_sensor_sets_execution_date_fn(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for call in _sensor_calls(tree):
        kwargs = {k.arg for k in call.keywords}
        assert kwargs & {"execution_date_fn", "execution_delta"}, (
            f"{path.name}:{call.lineno} ExternalTaskSensor waits for a logical date that never exists"
        )
