"""Router: /billing — usage stats and Stripe webhook handler (F6).

Usage endpoint:
    GET /billing/usage       — current month + history for the authenticated tenant

Stripe webhook:
    POST /billing/webhook    — receives and validates Stripe events
    Handles: customer.subscription.updated, invoice.paid, invoice.payment_failed

Stripe signature validation uses raw HMAC-SHA256, not the stripe-python SDK,
to keep the dependency list minimal.  Add stripe to requirements.txt and swap
in stripe.Webhook.construct_event() for production hardening.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import time

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status

from api.deps import get_tenant_db
from api.models.schemas import BillingUsageResponse, UsageMonth
from api.tenant import PLAN_LIMITS

router = APIRouter(prefix="/billing", tags=["billing"])
logger = logging.getLogger(__name__)

# ─── Usage ────────────────────────────────────────────────────────────────────


@router.get("/usage", response_model=BillingUsageResponse)
def get_billing_usage(
    months: int = Query(default=3, ge=1, le=12),
    request: Request = None,
    conn=Depends(get_tenant_db),
) -> BillingUsageResponse:
    """Return event usage for the current billing month and recent history.

    Also returns the plan limit so the frontend can render a usage meter.
    """
    from api.tenant import fetch_current_usage, fetch_tenant_usage

    tenant = request.state.tenant
    current = fetch_current_usage(tenant.tenant_id, conn)
    history = fetch_tenant_usage(tenant.tenant_id, months, conn)
    limit = PLAN_LIMITS[tenant.plan]["events_per_month"]

    return BillingUsageResponse(
        tenant_id=tenant.tenant_id,
        plan=tenant.plan,
        current_month_events=current,
        plan_limit=limit,
        usage_pct=round(current / limit * 100, 1) if limit else None,
        history=[UsageMonth(**r) for r in history],
    )


# ─── Stripe webhook ───────────────────────────────────────────────────────────


# Stripe's own libraries reject signatures older than five minutes (replay protection).
_STRIPE_TOLERANCE_SECONDS = 300


def _validate_stripe_signature(
    body: bytes,
    sig_header: str,
    secret: str,
    now: float | None = None,
    tolerance: int = _STRIPE_TOLERANCE_SECONDS,
) -> bool:
    """Validate a Stripe-Signature header (HMAC-SHA256).

    Header format: "t=<timestamp>,v1=<signature>[,v1=<signature>…]". Stripe sends
    several v1 values while a signing secret is being rotated, so any of them
    may match. Signed payload: "<timestamp>.<body>". An empty secret never
    validates: an unsigned webhook could otherwise change any tenant's plan.
    """
    if not secret:
        return False
    try:
        pairs = [part.split("=", 1) for part in sig_header.split(",") if "=" in part]
        timestamp = next(v for k, v in pairs if k.strip() == "t")
        signatures = [v for k, v in pairs if k.strip() == "v1"]
        current = time.time() if now is None else now
        if abs(current - int(timestamp)) > tolerance:
            return False
        signed = timestamp.encode() + b"." + body
        expected = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
        return any(hmac.compare_digest(expected, sig) for sig in signatures)
    except (StopIteration, ValueError, TypeError):  # TypeError: non-ASCII signature
        return False


@router.post("/webhook", status_code=200)
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(default="", alias="Stripe-Signature"),
) -> dict:
    """Receive and process Stripe webhook events.

    Validates the Stripe-Signature header before processing.
    Idempotent: skips events already recorded in stripe_webhook_events.
    """
    body = await request.body()

    secret = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Stripe webhook is disabled — set STRIPE_WEBHOOK_SECRET to enable.",
        )
    if not _validate_stripe_signature(body, stripe_signature, secret):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Stripe signature.",
        )

    try:
        event = json.loads(body)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Malformed JSON payload.")

    event_id = event.get("id", "")
    event_type = event.get("type", "")

    if not event_id:
        raise HTTPException(status_code=400, detail="Missing event id.")

    # Public schema, outside any tenant: the webhook is authenticated by its signature.
    from api import deps

    conn = deps._open_connection()
    try:
        # Idempotency check
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM public.stripe_webhook_events WHERE stripe_event_id = %s",
                (event_id,),
            )
            if cur.fetchone():
                logger.info("Stripe event %s already processed — skipping.", event_id)
                return {"status": "duplicate"}

        _handle_stripe_event(event_type, event, conn)

        # Record the event
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.stripe_webhook_events (stripe_event_id, type, payload)
                VALUES (%s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (event_id, event_type, json.dumps(event)),
            )
        conn.commit()
        logger.info("Stripe event processed: %s (%s)", event_type, event_id)
    except Exception as exc:
        conn.rollback()
        logger.exception("Stripe webhook processing failed: %s", exc)
        raise HTTPException(status_code=500, detail="Webhook processing error.") from exc
    finally:
        conn.close()

    return {"status": "ok", "event_type": event_type}


def _handle_stripe_event(event_type: str, event: dict, conn) -> None:
    """Dispatch Stripe event to the appropriate handler."""
    obj = event.get("data", {}).get("object", {})

    if event_type == "customer.subscription.updated":
        _handle_subscription_updated(obj, conn)
    elif event_type == "invoice.paid":
        _handle_invoice_paid(obj, conn)
    elif event_type == "invoice.payment_failed":
        _handle_payment_failed(obj, conn)
    else:
        logger.debug("Unhandled Stripe event type: %s", event_type)


def _handle_subscription_updated(sub: dict, conn) -> None:
    customer_id = sub.get("customer", "")
    new_plan = _stripe_plan_to_internal(sub.get("items", {}).get("data", [{}])[0])

    if not customer_id or not new_plan:
        return

    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE public.tenants
               SET plan = %s, stripe_subscription_id = %s, updated_at = NOW()
             WHERE stripe_customer_id = %s
            """,
            (new_plan, sub.get("id", ""), customer_id),
        )
    logger.info("Subscription updated: customer=%s plan=%s", customer_id, new_plan)


def _handle_invoice_paid(invoice: dict, conn) -> None:
    customer_id = invoice.get("customer", "")
    if not customer_id:
        return
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE public.tenants SET active = true, updated_at = NOW() WHERE stripe_customer_id = %s",
            (customer_id,),
        )
    logger.info("Invoice paid: customer=%s — tenant re-activated if suspended.", customer_id)


def _handle_payment_failed(invoice: dict, conn) -> None:
    # Don't immediately deactivate on first failure — Stripe retries.
    # Log only; dunning management is handled externally.
    customer_id = invoice.get("customer", "")
    amount = invoice.get("amount_due", 0) / 100  # cents → dollars
    logger.warning(
        "Invoice payment failed: customer=%s amount=$%.2f — dunning initiated.",
        customer_id,
        amount,
    )


def _stripe_plan_to_internal(item: dict) -> str | None:
    """Map a Stripe subscription item to an internal plan name."""
    price_id = (item.get("price") or {}).get("id", "")
    product_id = (item.get("price") or {}).get("product", "")

    # These mappings are set via env vars so they can change without a deploy
    plan_map = {
        os.environ.get("STRIPE_PRICE_STARTER", ""): "starter",
        os.environ.get("STRIPE_PRICE_PRO", ""): "pro",
        os.environ.get("STRIPE_PRICE_ENTERPRISE", ""): "enterprise",
    }
    return plan_map.get(price_id) or plan_map.get(product_id)
