import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.auth.router import router as auth
from app.core import cache, db, errors
from app.core.config import settings
from app.evals.router import router as evals
from app.orders.router import router as orders
from app.payments.router import router as payments
from app.riders.router import router as riders
from app.riders.service import sweeper
from app.dispatch import service as dispatch 
from app.tracking.router import router as tracking 
from app.auth.router import seed_admin 
from app.support.router import router as support 
from fastapi.responses import RedirectResponse

@asynccontextmanager
async def lifespan(_):
    await db.connect()
    await seed_admin()
    tasks = [asyncio.create_task(t) for t in (
        sweeper(), dispatch.worker(),
        dispatch.every(1, dispatch.expire),
        dispatch.every(2, dispatch.reconcile))]
    yield
    for t in tasks:
        t.cancel()
    await cache.r.aclose()
    await db.close()

app = FastAPI(title="Tomato Live", lifespan=lifespan)
errors.install(app)

for router in (auth, orders, payments, riders, tracking, support):
    app.include_router(router)
if settings.enable_eval:
    app.include_router(evals)

@app.get("/health")
async def health():
    await db.get_pool().fetchval("SELECT 1")
    return {"ok": True}

@app.get("/", include_in_schema=False)
async def root():
    return RedirectResponse("/docs")