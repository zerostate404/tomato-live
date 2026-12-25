from decimal import Decimal
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field
from app.core.security import require
from . import service

router = APIRouter(prefix="/api/orders", tags=["orders"])

class Point(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)

class Item(BaseModel):
    name: str = "item"
    qty: int = Field(1, ge=1, le=100)
    price: Decimal = Field(Decimal(0), ge=0, le=100000, decimal_places=2)

class NewOrder(BaseModel):
    restaurant_id: UUID
    items: list[Item] = Field(default_factory=list, max_length=50)
    total: Decimal | None = Field(None, gt=0, le=1000000, decimal_places=2)
    drop: Point | None = None

class StatusChange(BaseModel):
    status: Literal["ACCEPTED", "READY", "PICKED_UP", "DELIVERED", "CANCELLED"]

@router.post("", status_code=201)
async def create(body: NewOrder,
                 key: str = Header(alias="Idempotency-Key", min_length=1, max_length=200),
                 user=Depends(require("customer"))):
    return await service.create(user["sub"], key, body)

@router.get("/{order_id}")
async def get(order_id: UUID,
              user=Depends(require("customer", "restaurant", "rider", "admin"))):
    return await service.get(order_id, user)

@router.post("/{order_id}/status")
async def status(order_id: UUID, body: StatusChange,
                 user=Depends(require("customer", "restaurant", "rider", "admin"))):
    return await service.change_status(order_id, body.status, user)