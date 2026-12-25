import asyncio, logging
from app.core.cache import r
from app.core.db import get_pool
from app.core.errors import AppError
from app.riders.service import nearest
from .queue import QUEUE, enqueue

LOCK_ORDER = "SELECT 1 FROM orders WHERE id=$1 FOR UPDATE"
FREE_SLOT = "UPDATE riders SET load=load-1 WHERE user_id=$1"

async def dispatch(order_id):
    async with get_pool().acquire() as c, c.transaction():
        o = await c.fetchrow(
            """SELECT s.lat, s.lng FROM orders o
               JOIN restaurants s ON s.user_id=o.restaurant_id
               WHERE o.id=$1 AND o.status='READY' AND o.rider_id IS NULL
               FOR UPDATE OF o SKIP LOCKED""", order_id)
        if not o or await c.fetchval(
                "SELECT 1 FROM offers WHERE order_id=$1 AND status IN ('PENDING','ACCEPTED')",
                order_id):
            return
        skip = {str(x["rider_id"]) for x in await c.fetch(
            """SELECT rider_id FROM offers WHERE order_id=$1
               AND expires_at > now() - interval '2 minutes'""", order_id)}
        near = [rid for rid, _ in await nearest(o["lat"], o["lng"], limit=500)
                if rid not in skip]
        free = {str(x["user_id"]) for x in await c.fetch(
            "SELECT user_id FROM riders WHERE user_id = ANY($1::uuid[]) AND load<capacity",
            near)}
        for rider_id in near:
            if rider_id in free and await c.fetchval(
                    """UPDATE riders SET load=load+1
                       WHERE user_id=$1 AND load<capacity RETURNING user_id""", rider_id):
                await c.execute(
                    """INSERT INTO offers(order_id,rider_id,expires_at)
                       VALUES($1,$2,now()+interval '30 seconds')""", order_id, rider_id)
                return

async def pending(rider_id):
    rows = await get_pool().fetch(
        """SELECT id, order_id FROM offers
           WHERE rider_id=$1 AND status='PENDING' AND expires_at>now()""", rider_id)
    return [{"offer_id": str(x["id"]), "order_id": str(x["order_id"])} for x in rows]

async def accept(rider_id, offer_id):
    async with get_pool().acquire() as c, c.transaction():
        order_id = await c.fetchval(
            "SELECT order_id FROM offers WHERE id=$1 AND rider_id=$2", offer_id, rider_id)
        if not order_id:
            raise AppError(404, "not_found", "Offer not found")
        await c.execute(LOCK_ORDER, order_id)
        won = await c.fetchval(
            """UPDATE offers SET status='ACCEPTED'
               WHERE id=$1 AND status='PENDING' AND expires_at>now() RETURNING id""", offer_id)
        if won:
            await c.execute("UPDATE orders SET rider_id=$2 WHERE id=$1", order_id, rider_id)
        elif await c.fetchval("SELECT status FROM offers WHERE id=$1", offer_id) != "ACCEPTED":
            raise AppError(409, "offer_expired", "Offer is no longer available")
    return {"order_id": str(order_id), "status": "ACCEPTED"}

async def expire():
    old = await get_pool().fetch(
        "SELECT id, order_id FROM offers WHERE status='PENDING' AND expires_at<=now()")
    for x in old:
        async with get_pool().acquire() as c, c.transaction():
            await c.execute(LOCK_ORDER, x["order_id"])
            rider = await c.fetchval(
                """UPDATE offers SET status='EXPIRED'
                   WHERE id=$1 AND status='PENDING' RETURNING rider_id""", x["id"])
            if rider:
                await c.execute(FREE_SLOT, rider)
        if rider:
            await enqueue(x["order_id"])

async def reconcile():
    rows = await get_pool().fetch(
        """SELECT id FROM orders o WHERE status='READY' AND rider_id IS NULL
           AND NOT EXISTS (SELECT 1 FROM offers f WHERE f.order_id=o.id
                           AND f.status IN ('PENDING','ACCEPTED'))
           ORDER BY created_at""")
    for x in rows:
        await enqueue(x["id"])

async def worker():
    while True:
        try:
            job = await r.bzpopmin(QUEUE, timeout=1)
            if job:
                await dispatch(job[1])
        except Exception:
            logging.exception("dispatch failed")
            await asyncio.sleep(1)

async def every(seconds, fn):
    while True:
        try:
            await fn()
        except Exception:
            logging.exception("%s failed", fn.__name__)
        await asyncio.sleep(seconds)