from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

class AppError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message

def body(status, code, message, details=None):
    return JSONResponse({"error": {"code": code, "message": message,
                                   "details": details}}, status_code=status)

def install(app: FastAPI):
    @app.exception_handler(AppError)
    async def app_error(_, e):
        return body(e.status, e.code, e.message)

    @app.exception_handler(RequestValidationError)
    async def invalid(_, e):
        details = [{"field": ".".join(map(str, x["loc"])), "issue": x["msg"]}
                   for x in e.errors()]
        return body(422, "validation_error", "Invalid request", details)

    @app.exception_handler(HTTPException)
    async def http_error(_, e):
        return body(e.status_code, "http_error", str(e.detail))

    @app.exception_handler(Exception)
    async def crash(_, e):
        return body(500, "internal_error", "Something went wrong")