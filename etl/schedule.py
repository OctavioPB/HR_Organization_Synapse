"""Cross-DAG scheduling helpers.

An ``ExternalTaskSensor`` with neither ``execution_delta`` nor
``execution_date_fn`` waits for an upstream run with the *same logical date*
as its own run. When the two DAGs have different cron schedules that run never
exists, so the sensor pokes until it times out and the run fails.

``latest_run_of(cron)`` gives the sensor an ``execution_date_fn`` that targets
the upstream DAG's most recent scheduled run that has started by the time this
run starts. With a daily upstream at 02:00 and a weekly downstream at Sunday
04:00, that is the same Sunday's 02:00 run.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from croniter import croniter

# Schedules of DAGs that other DAGs wait on. Both sides import them, so a
# change to an upstream schedule cannot silently break its sensors.
GRAPH_BUILDER_CRON = "0 2 * * *"  # daily 02:00 UTC
KNOWLEDGE_INGEST_CRON = "30 0 * * *"  # daily 00:30 UTC
ORG_HEALTH_CRON = "0 6 * * 1"  # Monday 06:00 UTC


def upstream_logical_date(cron: str, run_at: datetime) -> datetime:
    """Logical date of the latest run of ``cron`` that starts at or before ``run_at``.

    Airflow starts a cron run at the end of its data interval and stamps it
    with the interval's start. So the logical date is one cron step before
    the start time.
    """
    # +1 s so an upstream that starts at exactly ``run_at`` counts as started.
    started = croniter(cron, run_at + timedelta(seconds=1)).get_prev(datetime)
    return croniter(cron, started).get_prev(datetime)


def latest_run_of(cron: str) -> Callable[..., datetime]:
    """``execution_date_fn`` for a sensor that waits on a DAG scheduled with ``cron``."""

    def _execution_date_fn(logical_date: datetime, **context) -> datetime:
        run_at = context.get("data_interval_end") or logical_date
        return upstream_logical_date(cron, run_at)

    return _execution_date_fn
