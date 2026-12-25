import asyncio, json, math, time
from app.core.cache import r
from app.core.db import get_pool
from app.riders.service import GEO, SEEN, TTL

SPEED_MPS = 20 / 3.6  # assumed city speed, 20 km/h
PREP_S, HANDOFF_S, ASSIGN_S = 600, 120, 60

def travel(a, b):
    """Seconds between two (lat, lng) points; 1.3 approximates road detours."""
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = (math.sin((la2 - la1) / 2) ** 2
         + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
    return 2 * 6371000 * math.asin(math.sqrt(h)) * 1.3 / SPEED_MPS

async def rider_position(rider_id):
    if not rider_id:
        return None
    seen = await r.zscore(SEEN, str(rider_id))
    pos = (await r.geopos(GEO, str(rider_id)))[0]
    if not pos or not seen or seen < time.time() - TTL:
        return None
    return {"lat": round(pos[1], 6), "lng": round(pos[0], 6)}

def eta(o, rider):
    if o["status"] in ("DELIVERED", "CANCELLED"):
        return None
    shop, drop = (o["rlat"], o["rlng"]), (o["drop_lat"], o["drop_lng"])
    here = (rider["lat"], rider["lng"]) if rider else None
    if o["status"] == "PICKED_UP":
        return round(travel(here or shop, drop))
    prep = 0 if o["status"] == "READY" else max(PREP_S - o["age"], 60)
    to_shop = travel(here, shop) if here else ASSIGN_S
    return round(max(prep, to_shop) + HANDOFF_S + travel(shop, drop))

def sse(event, data):
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"

async def snapshot(order_id):
    return await get_pool().fetchrow(
        """SELECT o.status, o.rider_id, o.drop_lat, o.drop_lng,
                  s.lat AS rlat, s.lng AS rlng,
                  EXTRACT(EPOCH FROM now()-o.created_at)::float8 AS age
           FROM orders o JOIN restaurants s ON s.user_id=o.restaurant_id
           WHERE o.id=$1""", order_id)

async def stream(order_id, request):
    last_event, last_state, beat = 0, None, time.time()
    while not await request.is_disconnected():
        o = await snapshot(order_id)
        events = await get_pool().fetch(
            "SELECT id,status,at FROM order_events WHERE order_id=$1 AND id>$2 ORDER BY id",
            order_id, last_event)
        for e in events:
            last_event = e["id"]
            yield sse("status", {"status": e["status"], "at": e["at"].isoformat()})

        rider = await rider_position(o["rider_id"])
        state = (str(o["rider_id"]) if o["rider_id"] else None, rider, o["status"])
        if state != last_state:
            last_state = state
            yield sse("location", {"rider_id": state[0], "rider": rider,
                                   "status": o["status"], "eta_seconds": eta(o, rider)})
        if o["status"] in ("DELIVERED", "CANCELLED"):
            # send anything committed between the two queries above
            for e in await get_pool().fetch(
                    "SELECT status,at FROM order_events WHERE order_id=$1 AND id>$2 ORDER BY id",
                    order_id, last_event):
                yield sse("status", {"status": e["status"], "at": e["at"].isoformat()})
            return
        if time.time() - beat > 15:
            beat = time.time()
            yield ": keepalive\n\n"
        await asyncio.sleep(1)