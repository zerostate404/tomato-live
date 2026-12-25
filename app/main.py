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

@asynccontextmanager
async def lifespan(_):
    await db.connect()
    task = asyncio.create_task(sweeper())
    yield
    task.cancel()
    await cache.r.aclose()
    await db.close()

app = FastAPI(title="Tomato Live", lifespan=lifespan)
errors.install(app)

for router in (auth, orders, payments, riders):
    app.include_router(router)
if settings.enable_eval:
    app.include_router(evals)

@app.get("/health")
async def health():
    await db.get_pool().fetchval("SELECT 1")
    return {"ok": True}