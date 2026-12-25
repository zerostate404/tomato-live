import logging, time 
from app.core.cache import r 

QUEUE = "dispatch:queue"

async def enqueue(order_id):
    try:
        await r.zadd(QUEUE, {str(order_id): time.time()}, nx=True)
    except Exception:
        logging.exception("enqueue failed; reconciler will retry")
        