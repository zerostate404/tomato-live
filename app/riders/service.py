import asyncio, logging, time 
from app.core.cache import r 

GEO, SEEN, TTL = "riders:geo", "riders:seen", 60 

SWEEP = """
local old = redis.call('ZRANGEBYSCORE', KEYS[2], '-inf', ARGV[1], 'LIMIT', 0, 1000)
if #old > 0 then
    redis.call('ZREM', KEYS[1], unpack(old))
    redis.call('ZREM', KEYS[2], unpack(old))
end 
return #old
"""

async def ping(rider_id: str, lat: float, lng: float):
    async with r.pipeline(transaction=True) as p:
        p.geoadd(GEO, (lng, lat, rider_id))  # Redis takes lng first
        p.zadd(SEEN, {rider_id: time.time()})
        await p.execute()

async def nearest(lat: float, lng: float, radius_km: float = 5, limit: int = 50):
    found = await r.geosearch(GEO, longitude=lng, latitude=lat, radius=radius_km,
                              unit="km", sort="ASC", count=limit, withdist=True)
    if not found:
        return []
    seen = await r.zmscore(SEEN, [rid for rid, _ in found])
    cutoff = time.time() - TTL
    return [(rid, d) for (rid, d), s in zip(found, seen) if s and s > cutoff]

async def sweeper():
    while True:
        try:
            await r.eval(SWEEP, 2, GEO, SEEN, time.time() - TTL)
        except Exception:
            logging.exception("sweeper failed")
        await asyncio.sleep(10)