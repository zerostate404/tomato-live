import hashlib
from fastapi import Depends, Request
from .cache import r
from .errors import AppError

def limit(name: str, times: int, by: str = "ip", seconds: int = 60):
    async def check(request: Request):
        who = request.headers.get("authorization") if by == "token" else None
        who = who or request.headers.get("cf-connecting-ip") or request.client.host
        key = f"rl:{name}:{hashlib.sha256(who.encode()).hexdigest()}"
        async with r.pipeline(transaction=True) as p:
            p.set(key, 0, ex=seconds, nx=True)  # starts the window
            p.incr(key)
            _, count = await p.execute()
        if count > times:
            raise AppError(429, "rate_limited", "Too many requests, try again shortly")
    return Depends(check)