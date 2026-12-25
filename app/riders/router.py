from uuid import UUID
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from app.core.errors import AppError
from app.core.security import require
from . import service

router = APIRouter(prefix="/api/riders", tags=["riders"])

class Ping(BaseModel):
    lat: float = Field(ge=-85, le=85)   # Redis GEO latitude limit
    lng: float = Field(ge=-180, le=180)

@router.post("/{rider_id}/location")
async def location(rider_id: UUID, body: Ping, user=Depends(require("rider"))):
    if str(rider_id) != user["sub"]:
        raise AppError(403, "forbidden", "Not your rider account")
    await service.ping(user["sub"], body.lat, body.lng)
    return {"ok": True}