from fastapi import Request
from fastapi.responses import RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import get_settings

_PUBLIC_PATHS = {"/login", "/static"}


class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        settings = get_settings()

        if not settings.password_protected:
            return await call_next(request)

        # Allow login page and static assets without auth
        path = request.url.path
        if path == "/login" or path.startswith("/static"):
            return await call_next(request)

        session = request.session
        if not session.get("authenticated"):
            return RedirectResponse(url="/login", status_code=302)

        return await call_next(request)


def check_password(password: str) -> bool:
    settings = get_settings()
    return password == settings.app_password


def login(request: Request) -> None:
    request.session["authenticated"] = True


def logout(request: Request) -> None:
    request.session.clear()
