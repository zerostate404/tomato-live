from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.auth.router import router as auth
from app.core import db, errors
from app.core.config import settings
from app.evals.router import router as evals
from app.orders.router import router as orders
from app.payments.router import router as payments

@asynccontextmanager
async def lifespan(_):
    await db.connect()
    yield
    await db.close()

app = FastAPI(title="Tomato Live", lifespan=lifespan)
errors.install(app)

app.include_router(auth)
app.include_router(orders)
app.include_router(payments)\

if settings.enable_eval:
    app.include_router(evals)

@app.get("/health")
async def health():
    await db.get_pool().fetchval("SELECT 1")
    return {"ok": True}