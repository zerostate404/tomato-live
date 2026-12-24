from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.auth.router import router as auth
from app.core import db, errors
from app.core.config import settings
from app.evals.router import router as evals

@asynccontextmanager
async def lifespan(_):
    await db.connect()
    yield
    await db.close()

app = FastAPI(title="Tomato Live", lifespan=lifespan)
errors.install(app)
app.include_router(auth)
if settings.enable_eval:
    app.include_router(evals)

@app.get("/health")
async def health():
    await db.get_pool().fetchval("SELECT 1")
    return {"ok": True}