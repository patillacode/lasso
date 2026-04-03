import json
from pathlib import Path

import bcrypt
from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import get_settings

_PUBLIC_PATHS = {"/login", "/static"}


class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        settings = get_settings()

        if not settings.password_protected:
            return await call_next(request)

        path = request.url.path
        if path == "/login" or path.startswith("/static"):
            return await call_next(request)

        if not request.session.get("authenticated"):
            return RedirectResponse(url="/login", status_code=302)

        return await call_next(request)


def load_passwords(path: str) -> dict[str, str]:
    p = Path(path)
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("{}")
        return {}
    try:
        return json.loads(p.read_text())
    except (json.JSONDecodeError, OSError):
        return {}


def check_password(password: str) -> tuple[bool, bool]:
    """Returns (authenticated, is_admin)."""
    settings = get_settings()

    if settings.admin_password and password == settings.admin_password:
        return True, True

    passwords = load_passwords(settings.passwords_file)
    for hashed in passwords.values():
        if bcrypt.checkpw(password.encode(), hashed.encode()):
            return True, False

    return False, False


def login(request: Request, is_admin: bool = False) -> None:
    request.session["authenticated"] = True
    if is_admin:
        request.session["is_admin"] = True


def logout(request: Request) -> None:
    request.session.clear()


def require_admin(request: Request) -> None:
    if not request.session.get("is_admin"):
        raise HTTPException(status_code=403)


def add_password(path: str, label: str, plain_password: str) -> None:
    passwords = load_passwords(path)
    passwords[label] = bcrypt.hashpw(plain_password.encode(), bcrypt.gensalt()).decode()
    Path(path).write_text(json.dumps(passwords, indent=2))


def delete_password(path: str, label: str) -> bool:
    passwords = load_passwords(path)
    if label not in passwords:
        return False
    del passwords[label]
    Path(path).write_text(json.dumps(passwords, indent=2))
    return True
