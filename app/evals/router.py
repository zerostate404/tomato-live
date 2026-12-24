from fastapi import APIRouter
from pydantic import BaseModel, Field
from app.core.db import get_pool
from app.core.security import make_token

router = APIRouter(prefix="/api/eval", tags=["eval"])

class Point(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)

class Actors(BaseModel):
    riders: int = Field(0, ge=0, le=500)
    restaurants: int = Field(0, ge=0, le=500)
    customers: int = Field(0, ge=0, le=500)
    near: Point
    rider_capacity: int = Field(2, ge=1, le=10)

@router.post("/actors")
async def actors(a: Actors):
    out = {"riders": [], "restaurants": [], "customers": []}
    async with get_pool().acquire() as c, c.transaction():
        async def user(role):
            uid = await c.fetchval("INSERT INTO users(role) VALUES($1) RETURNING id", role)
            return {"id": str(uid), "token": make_token(uid, role)}

        for _ in range(a.riders):
            u = await user("rider")
            await c.execute("INSERT INTO riders(user_id,capacity) VALUES($1,$2)",
                            u["id"], a.rider_capacity)
            out["riders"].append({**u, "capacity": a.rider_capacity})
        for _ in range(a.restaurants):
            u = await user("restaurant")
            await c.execute("INSERT INTO restaurants VALUES($1,$2,$3)",
                            u["id"], a.near.lat, a.near.lng)
            out["restaurants"].append(u)
        for _ in range(a.customers):
            out["customers"].append(await user("customer"))
    return out