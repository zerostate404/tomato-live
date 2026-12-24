import asyncpg
from .config import settings

pool: asyncpg.Pool | None = None

async def connect():
    global pool
    pool = await asyncpg.create_pool(settings.database_url, min_size=2, max_size=10)

async def close():
    await pool.close()

def get_pool() -> asyncpg.pool:
    return pool 