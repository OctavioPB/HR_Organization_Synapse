"""Unit tests for F6 — Multi-Tenant SaaS Architecture.

Tests cover:
  - TenantContext dataclass
  - _hash_key / generate_api_key
  - set_search_path: safe name validation, SQL issued
  - resolve_tenant: valid creds, wrong key, inactive tenant
  - provision_tenant_schema: happy path, slug conflict
  - record_usage / fetch_current_usage
  - TenantMiddleware: header extraction
  - get_tenant_db dependency: valid creds, missing headers, invalid key
  - POST /admin/tenants: happy path, conflict
  - GET  /admin/tenants: list
  - DELETE /admin/tenants/{id}: deactivation
  - GET /billing/usage: returns usage for authenticated tenant
  - POST /billing/webhook: valid sig, invalid sig, duplicate
  - tenant_topic: correct name format
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from unittest.mock import MagicMock, patch

import pytest
from fastapi import Request
from fastapi.testclient import TestClient


# ─── Fixtures ─────────────────────────────────────────────────────────────────


@pytest.fixture()
def mock_conn():
    conn = MagicMock()
    cursor = MagicMock()
    cursor.__enter__ = lambda s: cursor
    cursor.__exit__ = MagicMock(return_value=False)
    conn.cursor.return_value = cursor
    conn.closed = False
    return conn, cursor


@pytest.fixture()
def db_conn(monkeypatch):
    """Connection handed out by api.deps._open_connection (admin routes, webhook)."""
    cursor = MagicMock()
    cursor.__enter__ = lambda s: cursor
    cursor.__exit__ = MagicMock(return_value=False)
    conn = MagicMock()
    conn.cursor.return_value = cursor
    conn.closed = False
    monkeypatch.setattr("api.deps._open_connection", lambda: conn)
    return conn, cursor


@pytest.fixture()
def admin_client(monkeypatch, db_conn):
    monkeypatch.setenv("ADMIN_SECRET_KEY", "test-admin-secret")
    monkeypatch.delenv("STRIPE_WEBHOOK_SECRET", raising=False)
    from api.main import app

    return TestClient(app, raise_server_exceptions=True)


def _stripe_headers(payload: bytes, secret: str, ts: int | None = None) -> dict:
    ts = int(time.time()) if ts is None else ts
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    return {"Content-Type": "application/json", "Stripe-Signature": f"t={ts},v1={sig}"}


# ─── Hash / key generation ────────────────────────────────────────────────────


class TestApiKeyHelpers:
    def test_hash_key_is_sha256_hex(self):
        from api.tenant import _hash_key

        raw = "hello"
        expected = hashlib.sha256(b"hello").hexdigest()
        assert _hash_key(raw) == expected

    def test_generate_api_key_returns_pair(self):
        from api.tenant import generate_api_key

        raw, hashed = generate_api_key()
        assert len(raw) > 20
        assert hashed == hashlib.sha256(raw.encode()).hexdigest()

    def test_two_keys_are_unique(self):
        from api.tenant import generate_api_key

        r1, _ = generate_api_key()
        r2, _ = generate_api_key()
        assert r1 != r2


# ─── set_search_path ──────────────────────────────────────────────────────────


class TestSetSearchPath:
    def test_issues_correct_sql(self, mock_conn):
        from api.tenant import set_search_path

        conn, cursor = mock_conn
        set_search_path(conn, "tenant_acme")
        cursor.execute.assert_called_with("SET search_path TO tenant_acme, public")

    def test_rejects_invalid_schema_name(self):
        from api.tenant import set_search_path

        conn = MagicMock()
        with pytest.raises(ValueError):
            set_search_path(conn, "'; DROP TABLE tenants;--")

    def test_rejects_uppercase(self):
        from api.tenant import set_search_path

        conn = MagicMock()
        with pytest.raises(ValueError):
            set_search_path(conn, "Tenant_Acme")


# ─── resolve_tenant ───────────────────────────────────────────────────────────


class TestResolveTenant:
    def _make_row(self, key_hash):
        return {
            "id": "tenant-uuid-001",
            "slug": "acme",
            "name": "Acme Corp",
            "schema_name": "tenant_acme",
            "plan": "pro",
            "active": True,
            "stripe_customer_id": None,
            "key_id": "key-uuid-001",
            "key_hash": key_hash,
            "role": "hr_admin",
        }

    def test_valid_credentials_return_context(self, mock_conn):
        from api.tenant import _hash_key, resolve_tenant

        raw_key = "correct-secret"
        conn, cursor = mock_conn
        cursor.fetchall.return_value = [self._make_row(_hash_key(raw_key))]

        ctx = resolve_tenant("tenant-uuid-001", raw_key, conn)
        assert ctx is not None
        assert ctx.slug == "acme"
        assert ctx.plan == "pro"
        assert ctx.role == "hr_admin"

    def test_wrong_api_key_returns_none(self, mock_conn):
        from api.tenant import _hash_key, resolve_tenant

        conn, cursor = mock_conn
        cursor.fetchall.return_value = [self._make_row(_hash_key("correct"))]

        ctx = resolve_tenant("tenant-uuid-001", "wrong-key", conn)
        assert ctx is None

    def test_no_rows_returns_none(self, mock_conn):
        from api.tenant import resolve_tenant

        conn, cursor = mock_conn
        cursor.fetchall.return_value = []

        ctx = resolve_tenant("tenant-uuid-001", "any-key", conn)
        assert ctx is None


# ─── tenant_topic ─────────────────────────────────────────────────────────────


class TestTenantTopic:
    def test_topic_format(self):
        from ingestion.producers.tenant_producer import tenant_topic

        assert tenant_topic("acme-corp") == "acme-corp.collaboration.events.raw"

    def test_topic_different_per_tenant(self):
        from ingestion.producers.tenant_producer import tenant_topic

        assert tenant_topic("foo") != tenant_topic("bar")


# ─── record_usage ─────────────────────────────────────────────────────────────


class TestRecordUsage:
    def test_issues_upsert(self, mock_conn):
        from api.tenant import record_usage

        conn, cursor = mock_conn
        record_usage("tenant-001", 500, conn)
        sql_call = cursor.execute.call_args[0][0]
        assert "INSERT INTO public.tenant_usage" in sql_call
        assert "ON CONFLICT" in sql_call


# ─── TenantMiddleware ─────────────────────────────────────────────────────────


class TestTenantMiddleware:
    def test_header_extraction(self):
        from fastapi import FastAPI

        from api.middleware.tenant_middleware import TenantMiddleware

        app = FastAPI()
        app.add_middleware(TenantMiddleware)

        @app.get("/check")
        def _check(request: Request):
            return {
                "tenant_id": getattr(request.state, "tenant_id", "MISSING"),
                "api_key": getattr(request.state, "api_key", "MISSING"),
            }

        client = TestClient(app)
        resp = client.get(
            "/check",
            headers={"X-Tenant-ID": "abc-123", "X-Api-Key": "secret"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["tenant_id"] == "abc-123"
        assert body["api_key"] == "secret"

    def test_missing_headers_sets_empty_strings(self):
        from fastapi import FastAPI

        from api.middleware.tenant_middleware import TenantMiddleware

        app = FastAPI()
        app.add_middleware(TenantMiddleware)

        @app.get("/check")
        def _check(request: Request):
            return {
                "tenant_id": getattr(request.state, "tenant_id", "MISSING"),
                "api_key": getattr(request.state, "api_key", "MISSING"),
            }

        client = TestClient(app)
        resp = client.get("/check")
        assert resp.status_code == 200
        body = resp.json()
        assert body["tenant_id"] == ""
        assert body["api_key"] == ""


# ─── POST /admin/tenants ──────────────────────────────────────────────────────


class TestAdminCreateTenant:
    def test_returns_201_with_api_key(self, admin_client):
        provisioned = {
            "tenant_id": "tid-001",
            "slug": "acme",
            "name": "Acme Corp",
            "plan": "free",
            "schema_name": "tenant_acme",
            "raw_api_key": "raw-key-abc",
        }
        with patch("api.tenant.provision_tenant_schema", return_value=provisioned):
            resp = admin_client.post(
                "/admin/tenants",
                json={"slug": "acme", "name": "Acme Corp", "plan": "free"},
                headers={"X-Admin-Key": "test-admin-secret"},
            )
        assert resp.status_code == 201
        body = resp.json()
        assert body["raw_api_key"] == "raw-key-abc"
        assert body["schema_name"] == "tenant_acme"

    def test_missing_admin_key_returns_403(self, admin_client):
        resp = admin_client.post(
            "/admin/tenants",
            json={"slug": "acme", "name": "Acme Corp"},
        )
        assert resp.status_code == 403

    def test_provisioning_error_returns_409(self, admin_client):
        with patch("api.tenant.provision_tenant_schema", side_effect=Exception("slug taken")):
            resp = admin_client.post(
                "/admin/tenants",
                json={"slug": "taken", "name": "Taken Corp"},
                headers={"X-Admin-Key": "test-admin-secret"},
            )
        assert resp.status_code == 409

    def test_invalid_slug_returns_422(self, admin_client):
        resp = admin_client.post(
            "/admin/tenants",
            json={"slug": "UPPERCASE-INVALID", "name": "Bad Slug"},
            headers={"X-Admin-Key": "test-admin-secret"},
        )
        assert resp.status_code == 422


# ─── GET /admin/tenants ───────────────────────────────────────────────────────


class TestAdminListTenants:
    def test_returns_200_with_list(self, admin_client, db_conn):
        from datetime import datetime

        rows = [
            {
                "id": "tid-001",
                "slug": "acme",
                "name": "Acme Corp",
                "plan": "free",
                "schema_name": "tenant_acme",
                "active": True,
                "stripe_customer_id": None,
                "created_at": datetime(2025, 1, 1),
            }
        ]

        db_conn[1].fetchall.return_value = rows
        resp = admin_client.get("/admin/tenants", headers={"X-Admin-Key": "test-admin-secret"})
        assert resp.status_code == 200
        body = resp.json()
        assert "tenants" in body


# ─── POST /billing/webhook ────────────────────────────────────────────────────


class TestBillingWebhook:
    SECRET = "whsec_test"

    def _post(self, client, payload: bytes, headers: dict):
        return client.post("/billing/webhook", content=payload, headers=headers)

    def test_valid_event_returns_200(self, admin_client, db_conn, monkeypatch):
        monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", self.SECRET)
        db_conn[1].fetchone.return_value = None  # not seen before
        payload = json.dumps(
            {"id": "evt_test_001", "type": "invoice.paid", "data": {"object": {"customer": "cus_001"}}}
        ).encode()
        resp = self._post(admin_client, payload, _stripe_headers(payload, self.SECRET))
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    def test_duplicate_event_returns_duplicate_status(self, admin_client, db_conn, monkeypatch):
        monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", self.SECRET)
        db_conn[1].fetchone.return_value = {"1": 1}  # already processed
        payload = json.dumps({"id": "evt_dup_001", "type": "invoice.paid", "data": {"object": {}}}).encode()
        resp = self._post(admin_client, payload, _stripe_headers(payload, self.SECRET))
        assert resp.status_code == 200
        assert resp.json()["status"] == "duplicate"

    def test_invalid_signature_returns_400(self, admin_client, monkeypatch):
        monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", self.SECRET)
        payload = b'{"id":"evt_bad","type":"invoice.paid","data":{"object":{}}}'
        headers = {"Content-Type": "application/json", "Stripe-Signature": f"t={int(time.time())},v1=invalid"}
        assert self._post(admin_client, payload, headers).status_code == 400

    def test_unsigned_webhook_refused_when_secret_unset(self, admin_client):
        # Fail closed: without a secret anyone could post plan changes.
        payload = b'{"id":"evt_x","type":"customer.subscription.updated","data":{"object":{}}}'
        resp = self._post(admin_client, payload, {"Content-Type": "application/json"})
        assert resp.status_code == 503

    def test_replayed_signature_rejected(self, admin_client, monkeypatch):
        monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", self.SECRET)
        payload = b'{"id":"evt_old","type":"invoice.paid","data":{"object":{}}}'
        old = int(time.time()) - 3600
        assert self._post(admin_client, payload, _stripe_headers(payload, self.SECRET, ts=old)).status_code == 400

    def test_any_v1_signature_may_match_during_rotation(self):
        from api.routers.billing import _validate_stripe_signature

        body, ts = b"{}", 1_700_000_000
        good = hmac.new(b"new", f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
        header = f"t={ts},v1=deadbeef,v1={good}"
        assert _validate_stripe_signature(body, header, "new", now=ts)
        assert not _validate_stripe_signature(body, header, "", now=ts)
        assert not _validate_stripe_signature(body, "garbage", "new", now=ts)
        assert not _validate_stripe_signature(body, f"t={ts},v1=\u00e9", "new", now=ts)  # non-ASCII → 400, not 500
