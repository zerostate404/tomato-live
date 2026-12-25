import hashlib, hmac, json, time
from decimal import Decimal
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, ValidationError
from app.core.config import settings
from app.core.db import get_pool
from app.core.errors import AppError

router = APIRouter(prefix="/api/payments", tags=["payments"])

class Data(BaseModel):
    order_id: UUID
    amount: Decimal

class Event(BaseModel):
    id: str = Field(min_length=1, max_length=200)
    type: Literal["payment.succeeded"]
    data: Data

def verify(header: str, raw: bytes):
    try:
        parts = dict(p.split("=", 1) for p in header.split(","))
        t, sig = int(parts["t"]), parts["v1"]
    except (ValueError, KeyError):
        raise AppError(401, "bad_signature", "Malformed signature")
    expected = hmac.new(settings.webhook_secret.encode(),
                        f"{parts['t']}.".encode() + raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), sig.encode()):
        raise AppError(401, "bad_signature", "Signature mismatch")
    if abs(time.time() - t) > 300:
        raise AppError(401, "stale_signature", "Timestamp too old")

@router.post("/webhook")
async def webhook(request: Request):
    raw = await request.body()  # sign-check the exact bytes received
    verify(request.headers.get("x-signature", ""), raw)
    try:
        e = Event.model_validate(json.loads(raw))
    except (ValueError, ValidationError):
        raise AppError(422, "validation_error", "Invalid event")

    async with get_pool().acquire() as c, c.transaction():
        o = await c.fetchrow(
            "SELECT total,status FROM orders WHERE id=$1 FOR UPDATE", e.data.order_id)
        if not o:
            raise AppError(404, "not_found", "Order not found")
        new = await c.fetchval(
            """INSERT INTO payment_events(id,order_id) VALUES($1,$2)
               ON CONFLICT DO NOTHING RETURNING id""", e.id, e.data.order_id)
        if not new:
            return {"status": "duplicate"}
        if e.data.amount != o["total"]:
            raise AppError(422, "amount_mismatch", "Amount does not match order")
        if o["status"] == "CANCELLED":
            return {"status": "ignored"}
        await c.execute(
            "UPDATE orders SET paid_at=COALESCE(paid_at,now()) WHERE id=$1",
            e.data.order_id)
    return {"status": "ok"}