# Testing and code quality

> Technical reference for [Organizational Synapse](../README.md). Conventions and the recipe for adding a score are in [ENGINEERING.md](ENGINEERING.md).

## Running tests

```bash
make test         # unit + validation, exactly what CI runs (no database or Kafka needed)
make test-unit    # unit tests only
make test-int     # integration tests; needs docker compose up

# Single files
pytest tests/unit/test_graph_metrics.py
pytest tests/validation/real_network_evaluator.py   # needs: python scripts/fetch_external_data.py
```

The suite has about 780 tests. Unit tests mock the database with `dependency_overrides` or a mocked connection. The few tests that need Postgres (the HRIS identity tests) or a free Redis port skip or fail clearly when the service is missing. Two cache tests fail when a Redis is running locally on 6379 (LESSONS_LEARNED open item 7).

pytest is configured in `pyproject.toml` (`[tool.pytest.ini_options]`). Validation suites are collected from `*_validator.py` and `*_evaluator.py` as well as `test_*.py`.

**Coverage.** CI measures `api`, `etl`, `graph`, `ingestion`, `mcp_server` and `ml` and uploads to Codecov. Locally:

```bash
pytest tests/unit tests/validation --cov=api --cov=etl --cov=graph --cov=ingestion --cov=mcp_server --cov=ml --cov-report=term-missing
```

## Code quality

Ruff and mypy are configured in `pyproject.toml`.

```bash
make lint      # ruff check + ruff format --check over api, etl, graph, ingestion, mcp_server, ml, scripts, tests
make format    # apply formatting
python -m mypy ingestion graph ml api --ignore-missing-imports
```

CI runs ruff over the same directories (`.github/workflows/ruff.yml`) and mypy over `graph/`, `ml/anomaly/` and `ml/features/` (`.github/workflows/ci.yml`). Ignored ruff rules are listed with their reasons under `[tool.ruff.lint]`.
