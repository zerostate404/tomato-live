from uuid import UUID
from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from app.core.security import bearer, require
from app.orders import service as orders
from . import service

router = APIRouter(prefix="/api/orders", tags=["tracking"])
check = require("customer", "restaurant", "rider", "admin")

@router.get("/{order_id}/track")
async def track(order_id: UUID, request: Request, token: str | None = None,
                cred: HTTPAuthorizationCredentials | None = Depends(bearer)):
    # browsers' EventSource can't set headers, so ?token= also works
    if not cred and token:
        cred = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    await orders.get(order_id, check(cred))  # 401/403/404 before streaming
    return StreamingResponse(service.stream(order_id, request),
                             media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})