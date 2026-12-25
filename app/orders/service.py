import hashlib, json
from decimal import Decimal
from app.core.db import get_pool
from app.core.errors import AppError
from app.dispatch.queue import enqueue

# (from, to): roles allowed
RULES = {
    ("PLACED", "ACCEPTED"): {"restaurant"},
    ("ACCEPTED", "READY"): {"restaurant"},
    ("READY", "PICKED_UP"): {"rider"},
    ("PICKED_UP", "DELIVERED"): {"rider"},
    ("PLACED", "CANCELLED"): {"customer", "restaurant", "admin"},
    ("ACCEPTED", "CANCELLED"): {"restaurant", "admin"},
    ("READY", "CANCELLED"): {"admin"},
}
OWNER = {"customer": "customer_id", "restaurant": "restaurant_id", "rider": "rider_id"}

def view(row):
    d = dict(row)
    d.pop("idempotency_key"); d.pop("request_hash")
    for k in ("id", "customer_id", "restaurant_id", "rider_id"):
        d[k] = str(d[k]) if d[k] else None
    d["total"] = float(d["total"])
    return d

def check_owner(order, user):
    col = OWNER.get(user["role"])  # admin has none
    if not order or (col and str(order[col]) != user["sub"]):
        raise AppError(404, "not_found", "Order not found")

async def create(customer_id, key, data):
    digest = hashlib.sha256(json.dumps(
        data.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()
    total = data.total or sum(
        (i.price * i.qty for i in data.items), Decimal(0)) or Decimal(100)

    async with get_pool().acquire() as c, c.transaction():
        rest = await c.fetchrow(
            "SELECT lat,lng FROM restaurants WHERE user_id=$1", data.restaurant_id)
        if not rest:
            raise AppError(404, "not_found", "Restaurant not found")
        lat, lng = (data.drop.lat, data.drop.lng) if data.drop else (rest["lat"], rest["lng"])

        row = await c.fetchrow(
            """INSERT INTO orders(customer_id,restaurant_id,total,drop_lat,drop_lng,
                                  idempotency_key,request_hash)
               VALUES($1,$2,$3,$4,$5,$6,$7)
               ON CONFLICT (customer_id,idempotency_key) DO NOTHING RETURNING *""",
            customer_id, data.restaurant_id, total, lat, lng, key, digest)
        if row:
            await c.execute("INSERT INTO order_events(order_id,status) VALUES($1,'PLACED')", row["id"])
        else:
            row = await c.fetchrow(
                "SELECT * FROM orders WHERE customer_id=$1 AND idempotency_key=$2",
                customer_id, key)
            if row["request_hash"] != digest:
                raise AppError(409, "idempotency_conflict", "Key reused with a different body")
    return view(row)

async def get(order_id, user):
    row = await get_pool().fetchrow("SELECT * FROM orders WHERE id=$1", order_id)
    check_owner(row, user)
    return view(row)

async def change_status(order_id, to, user):
    async with get_pool().acquire() as c, c.transaction():
        o = await c.fetchrow("SELECT * FROM orders WHERE id=$1 FOR UPDATE", order_id)
        check_owner(o, user)
        roles = RULES.get((o["status"], to))
        if roles is None:
            raise AppError(409, "illegal_transition", f"Cannot go from {o['status']} to {to}")
        if user["role"] not in roles:
            raise AppError(403, "forbidden", "Your role cannot make this change")
        if to == "ACCEPTED" and not o["paid_at"]:
            raise AppError(409, "payment_required", "Order is not paid yet")

        if to == "CANCELLED":  # close offers and free reserved slots
            freed = await c.fetch(
                """UPDATE offers SET status='CANCELLED'
                   WHERE order_id=$1 AND status IN ('PENDING','ACCEPTED')
                   RETURNING rider_id""", order_id)
            for f in freed:
                await c.execute("UPDATE riders SET load=load-1 WHERE user_id=$1", f["rider_id"])
        if to == "DELIVERED":
            await c.execute("UPDATE riders SET load=load-1 WHERE user_id=$1", o["rider_id"])

        row = await c.fetchrow(
            "UPDATE orders SET status=$2 WHERE id=$1 RETURNING *", order_id, to)
        await c.execute("INSERT INTO order_events(order_id,status) VALUES($1,$2)", order_id, to)
    if to == "READY":
        await enqueue(order_id)
    return view(row)