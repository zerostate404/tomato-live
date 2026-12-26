from uuid import UUID
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from app.core.db import get_pool
from app.core.security import require
from app.orders import service as orders
from . import service
from app.core.ratelimit import limit

router = APIRouter(prefix="/api/support", tags=["support"])

class Ask(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    order_id: UUID | None = None

@router.post("/ask", dependencies=[limit("support", 10, by="token")])
async def ask(body: Ask, user=Depends(require("customer"))):
    oid = body.order_id
    if oid:
        await orders.get(oid, user)  # 404 if it isn't theirs
    else:
        oid = await get_pool().fetchval(
            "SELECT id FROM orders WHERE customer_id=$1 ORDER BY created_at DESC LIMIT 1",
            user["sub"])
    if not oid:
        return {"answer": "You have no orders yet.", "order_id": None, "status": None}
    return await service.answer(body.question, oid)

@router.get("/delays")
async def delays(user=Depends(require("admin"))):
    rows = await get_pool().fetch(
        """SELECT id FROM orders WHERE status NOT IN ('DELIVERED','CANCELLED')
           ORDER BY created_at DESC LIMIT 100""")
    return {"delays": [{"order_id": str(x["id"]), **await service.get_delay_reason(x["id"])}
                       for x in rows]}