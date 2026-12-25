import asyncio, hashlib, hmac, json, os, random, time, uuid
from collections import Counter
import httpx

BASE = os.getenv("BASE", "http://localhost:8000")
SECRET = b"whsec_aiopen_r2_test"

def auth(token):
    return {"Authorization": f"Bearer {token}"}

async def setup(c, riders, orders, capacity):
    # random spot, so leftovers from earlier runs don't interfere
    near = {"lat": random.uniform(-60, 60), "lng": random.uniform(-170, 170)}
    a = (await c.post("/api/eval/actors", json={
        "riders": riders, "restaurants": 1, "customers": 1,
        "near": near, "rider_capacity": capacity})).json()
    for x in a["riders"]:
        (await c.post(f"/api/riders/{x['id']}/location", json=near,
                      headers=auth(x["token"]))).raise_for_status()
    cust, rest = a["customers"][0], a["restaurants"][0]

    async def ready_order():
        r = await c.post("/api/orders", json={"restaurant_id": rest["id"], "total": 250},
                         headers={**auth(cust["token"]), "Idempotency-Key": str(uuid.uuid4())})
        oid = r.json()["id"]
        body = json.dumps({"id": f"evt_{oid}", "type": "payment.succeeded",
                           "data": {"order_id": oid, "amount": 250}}).encode()
        t = int(time.time())
        sig = hmac.new(SECRET, f"{t}.".encode() + body, hashlib.sha256).hexdigest()
        (await c.post("/api/payments/webhook", content=body,
                      headers={"X-Signature": f"t={t},v1={sig}"})).raise_for_status()
        for s in ("ACCEPTED", "READY"):
            (await c.post(f"/api/orders/{oid}/status", json={"status": s},
                          headers=auth(rest["token"]))).raise_for_status()
        return oid

    ids = await asyncio.gather(*(ready_order() for _ in range(orders)))
    return a["riders"], cust, ids

async def offers(c, rider):
    r = await c.get(f"/api/riders/{rider['id']}/offers", headers=auth(rider["token"]))
    return r.json()["offers"]

def accept(c, rider, offer):
    return c.post(f"/api/riders/{rider['id']}/offers/{offer['offer_id']}/accept",
                  headers=auth(rider["token"]))

async def capacity_case():
    async with httpx.AsyncClient(base_url=BASE, timeout=30) as c:
        riders, cust, ids = await setup(c, riders=5, orders=15, capacity=2)
        await asyncio.sleep(6)
        held = [(r, o) for r in riders for o in await offers(c, r)]
        assert len(held) == 10, f"expected 10 offers, got {len(held)}"
        assert len({o["order_id"] for _, o in held}) == 10

        # every accept fired twice, all at once
        res = await asyncio.gather(*(accept(c, r, o) for r, o in held * 2))
        assert all(x.status_code == 200 for x in res)

        final = [(await c.get(f"/api/orders/{i}", headers=auth(cust["token"]))).json()
                 for i in ids]
        load = Counter(o["rider_id"] for o in final if o["rider_id"])
        assert sum(load.values()) == 10 and max(load.values()) <= 2

async def late_accept_case():
    async with httpx.AsyncClient(base_url=BASE, timeout=30) as c:
        riders, _, _ = await setup(c, riders=2, orders=1, capacity=1)
        await asyncio.sleep(3)
        first, second = riders
        if not await offers(c, first):
            first, second = second, first
        old = (await offers(c, first))[0]
        await asyncio.sleep(32)
        late = await accept(c, first, old)
        assert late.status_code == 409, late.text
        assert len(await offers(c, second)) == 1

def test_capacity_and_double_accept():
    asyncio.run(capacity_case())

def test_late_accept_moves_to_next_rider():
    asyncio.run(late_accept_case())