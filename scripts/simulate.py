import asyncio, hashlib, hmac, json, os, random, time, uuid
import httpx

BASE = os.getenv("BASE", "http://localhost:8000")
RIDERS, ORDERS = int(os.getenv("RIDERS", 100)), int(os.getenv("ORDERS", 200))
SPREAD = int(os.getenv("SPREAD", 120))  # seconds over which orders arrive
SECRET = b"whsec_aiopen_r2_test"

ready_at, offered_at, winners, delivered, errors = {}, {}, {}, set(), []
max_held = 0

async def call(c, method, path, token=None, **kw):
    headers = kw.pop("headers", {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        r = await c.request(method, path, headers=headers, **kw)
    except httpx.HTTPError as e:
        errors.append(type(e).__name__)
        return None
    if r.status_code >= 400 and r.status_code != 409:
        errors.append(f"{r.status_code} {method} {path.split('/')[2]}")
    return r if r.status_code < 300 else None

async def rider(c, me, near, stop):
    global max_held
    base, tk, held, tasks, last_ping = f"/api/riders/{me['id']}", me["token"], set(), [], 0
    pos = [near["lat"] + random.uniform(-.01, .01), near["lng"] + random.uniform(-.01, .01)]

    async def deliver(oid):
        await asyncio.sleep(random.uniform(5, 10))
        await call(c, "POST", f"/api/orders/{oid}/status", tk, json={"status": "PICKED_UP"})
        await asyncio.sleep(random.uniform(5, 10))
        held.discard(oid)
        if await call(c, "POST", f"/api/orders/{oid}/status", tk, json={"status": "DELIVERED"}):
            delivered.add(oid)

    await asyncio.sleep(random.random() * 2)
    while not stop.is_set():
        if time.time() - last_ping >= 5:
            pos = [p + random.uniform(-.0005, .0005) for p in pos]
            await call(c, "POST", f"{base}/location", tk, json={"lat": pos[0], "lng": pos[1]})
            last_ping = time.time()
        r = await call(c, "GET", f"{base}/offers", tk)
        for o in (r.json()["offers"] if r else []):
            oid = o["order_id"]
            offered_at.setdefault(oid, time.time())
            if await call(c, "POST", f"{base}/offers/{o['offer_id']}/accept", tk):
                winners.setdefault(oid, set()).add(me["id"])
                held.add(oid)
                max_held = max(max_held, len(held))
                tasks.append(asyncio.create_task(deliver(oid)))
        await asyncio.sleep(2)
    await asyncio.gather(*tasks)

async def order(c, i, actors):
    await asyncio.sleep(i * SPREAD / ORDERS)
    cust = random.choice(actors["customers"])
    rest = random.choice(actors["restaurants"])
    r = await call(c, "POST", "/api/orders", cust["token"],
                   headers={"Idempotency-Key": str(uuid.uuid4())},
                   json={"restaurant_id": rest["id"], "total": 250})
    if not r:
        return
    oid = r.json()["id"]
    body = json.dumps({"id": f"evt_{oid}", "type": "payment.succeeded",
                       "data": {"order_id": oid, "amount": 250}}).encode()
    t = int(time.time())
    sig = hmac.new(SECRET, f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    await call(c, "POST", "/api/payments/webhook", content=body,
               headers={"X-Signature": f"t={t},v1={sig}"})
    for s in ("ACCEPTED", "READY"):
        if s == "READY":
            ready_at[oid] = time.time()
        await call(c, "POST", f"/api/orders/{oid}/status", rest["token"], json={"status": s})

async def main():
    near = {"lat": random.uniform(-60, 60), "lng": random.uniform(-170, 170)}
    limits = httpx.Limits(max_connections=100)
    async with httpx.AsyncClient(base_url=BASE, timeout=30, limits=limits) as c:
        actors = (await c.post("/api/eval/actors", json={
            "riders": RIDERS, "restaurants": 5, "customers": 20,
            "near": near, "rider_capacity": 2})).json()
        stop, start = asyncio.Event(), time.time()
        fleet = [asyncio.create_task(rider(c, x, near, stop)) for x in actors["riders"]]
        await asyncio.gather(*(order(c, i, actors) for i in range(ORDERS)))
        while len(delivered) < ORDERS and time.time() - start < SPREAD + 180:
            await asyncio.sleep(1)
        stop.set()
        await asyncio.gather(*fleet)

    waits = sorted(offered_at[o] - ready_at[o] for o in offered_at if o in ready_at)
    pct = lambda p: round(waits[int(p * (len(waits) - 1))], 2) if waits else None
    print(f"orders={len(ready_at)} assigned={len(winners)} delivered={len(delivered)}")
    print(f"double_assignments={sum(len(v) > 1 for v in winners.values())} max_held={max_held}")
    print(f"ready_to_offer_seen p50={pct(.5)}s p95={pct(.95)}s")
    print(f"errors={len(errors)} sample={sorted(set(errors))[:8]}")
    print(f"took={round(time.time() - start)}s")

asyncio.run(main())