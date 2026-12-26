from typing import Literal
import asyncpg, bcrypt
from fastapi import APIRouter
from pydantic import BaseModel, Field, model_validator
from app.core.db import get_pool
from app.core.errors import AppError
from app.core.security import make_token
from app.core.ratelimit import limit

router = APIRouter(prefix="/api/auth", tags=["auth"])

class Login(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=72)

    @model_validator(mode="after")
    def bcrypt_limit(self):
        if len(self.password.encode()) > 72:
            raise ValueError("password too long")
        return self

class Register(Login):
    role: Literal["customer", "restaurant", "rider"]  # no self-made admins
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)

@router.post("/register", status_code=201)
async def register(r: Register):
    if r.role == "restaurant" and (r.lat is None or r.lng is None):
        raise AppError(422, "validation_error", "Restaurant needs lat and lng")
    hashed = bcrypt.hashpw(r.password.encode(), bcrypt.gensalt()).decode()
    async with get_pool().acquire() as c, c.transaction():
        try:
            uid = await c.fetchval(
                "INSERT INTO users(role,email,password_hash) VALUES($1,$2,$3) RETURNING id",
                r.role, r.email.lower(), hashed)
        except asyncpg.UniqueViolationError:
            raise AppError(409, "email_taken", "Email already registered")
        if r.role == "restaurant":
            await c.execute("INSERT INTO restaurants VALUES($1,$2,$3)", uid, r.lat, r.lng)
        if r.role == "rider":
            await c.execute("INSERT INTO riders(user_id,capacity) VALUES($1,2)", uid)
    return {"id": str(uid), "token": make_token(uid, r.role)}

@router.post("/login", dependencies=[limit("login", 10)])
async def login(r: Login):
    u = await get_pool().fetchrow(
        "SELECT id,role,password_hash FROM users WHERE email=$1", r.email.lower())
    if not u or not bcrypt.checkpw(r.password.encode(), u["password_hash"].encode()):
        raise AppError(401, "unauthorized", "Wrong email or password")
    return {"id": str(u["id"]), "token": make_token(u["id"], u["role"])}

async def seed_admin():
    from app.core.config import settings
    if settings.admin_email and settings.admin_password:
        hashed = bcrypt.hashpw(settings.admin_password.encode(), bcrypt.gensalt()).decode()
        await get_pool().execute(
            """INSERT INTO users(role,email,password_hash) VALUES('admin',$1,$2)
               ON CONFLICT (email) DO NOTHING""", settings.admin_email.lower(), hashed)