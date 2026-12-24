from datetime import datetime, timedelta, timezone
import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from .config import settings
from .errors import AppError

bearer = HTTPBearer(auto_error=False)

def make_token(user_id, role: str) -> str:
    exp = datetime.now(timezone.utc) + timedelta(hours=24)
    return jwt.encode({"sub": str(user_id), "role": role, "exp": exp},
                      settings.jwt_secret, algorithm="HS256")

def require(*roles: str):
    def check(cred: HTTPAuthorizationCredentials | None = Depends(bearer)):
        if not cred:
            raise AppError(401, "unauthorized", "Missing token")
        try:
            user = jwt.decode(cred.credentials, settings.jwt_secret,
                              algorithms=["HS256"])
        except jwt.PyJWTError:
            raise AppError(401, "unauthorized", "Invalid or expired token")
        if user["role"] not in roles:
            raise AppError(403, "forbidden", "Role not allowed")
        return user
    return check