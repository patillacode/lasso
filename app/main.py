import asyncio
import json
import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Form, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from app.auth import (
    AuthMiddleware,
    add_password,
    check_password,
    delete_password,
    load_passwords,
    login,
    logout,
    require_admin,
)
from app.cleaner import cleanup_loop
from app.config import get_settings
from app.downloader import (
    Mode,
    JobStatus,
    clip_video,
    get_file_path,
    get_job,
    start_download,
)

settings = get_settings()

BASE_DIR = Path(__file__).parent


@asynccontextmanager
async def lifespan(app: FastAPI):
    Path(settings.download_dir).mkdir(parents=True, exist_ok=True)
    task = asyncio.create_task(cleanup_loop())
    yield
    task.cancel()


app = FastAPI(lifespan=lifespan)

app.add_middleware(AuthMiddleware)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    session_cookie="lasso_session",
    https_only=False,
)

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


# ── Auth ──────────────────────────────────────────────────────────────────────

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    if not settings.password_protected:
        return RedirectResponse(url="/", status_code=302)
    return templates.TemplateResponse(request, "login.html", {"error": None})


@app.post("/login", response_class=HTMLResponse)
async def login_post(request: Request, password: str = Form(...)):
    authenticated, is_admin = check_password(password)
    if authenticated:
        login(request, is_admin=is_admin)
        return RedirectResponse(url="/", status_code=302)
    return templates.TemplateResponse(request, "login.html", {"error": "Invalid password"})


@app.post("/logout")
async def logout_post(request: Request):
    logout(request)
    return RedirectResponse(url="/login", status_code=302)


@app.get("/admin", response_class=HTMLResponse)
async def admin_page(request: Request, _=Depends(require_admin)):
    passwords = load_passwords(settings.passwords_file)
    return templates.TemplateResponse(
        request,
        "admin.html",
        {"labels": list(passwords.keys()), "ttl_minutes": settings.file_ttl_minutes},
    )


@app.post("/admin/passwords")
async def admin_add_password(
    request: Request,
    label: str = Form(...),
    password: str = Form(...),
    _=Depends(require_admin),
):
    label = label.strip()
    if not label or not password:
        passwords = load_passwords(settings.passwords_file)
        return templates.TemplateResponse(
            request,
            "admin.html",
            {
                "labels": list(passwords.keys()),
                "ttl_minutes": settings.file_ttl_minutes,
                "error": "Label and password are required.",
            },
            status_code=400,
        )
    add_password(settings.passwords_file, label, password)
    return RedirectResponse(url="/admin", status_code=302)


@app.delete("/admin/passwords/{label}")
async def admin_delete_password(label: str, _=Depends(require_admin)):
    found = delete_password(settings.passwords_file, label)
    if not found:
        return JSONResponse({"error": "Label not found"}, status_code=404)
    return JSONResponse({"ok": True})


# ── Main page ─────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(
        request,
        "index.html",
        {"ttl_minutes": settings.file_ttl_minutes},
    )


# ── Download ──────────────────────────────────────────────────────────────────

@app.post("/download")
async def download(url: str = Form(...), mode: str = Form(...)):
    try:
        m = Mode(mode)
    except ValueError:
        return JSONResponse({"error": "Invalid mode"}, status_code=400)

    job = await start_download(url, m)
    return JSONResponse({"job_id": job.job_id, "existing": job.status == JobStatus.FINISHED})


@app.get("/progress/{job_id}")
async def progress(job_id: str):
    job = get_job(job_id)
    if not job:
        return JSONResponse({"error": "Job not found"}, status_code=404)

    async def event_stream():
        # If job already finished (dedup case), emit a single finished event
        if job.status == JobStatus.FINISHED:
            data = json.dumps(
                {"status": "finished", "filename": job.filename, "job_id": job.job_id, "title": job.title}
            )
            yield f"data: {data}\n\n"
            return

        if job.status == JobStatus.ERROR:
            yield f"data: {json.dumps({'status': 'error', 'message': 'Job failed'})}\n\n"
            return

        while True:
            try:
                event = await asyncio.wait_for(job.queue.get(), timeout=30)
            except asyncio.TimeoutError:
                yield "data: {\"status\": \"heartbeat\"}\n\n"
                continue

            yield f"data: {json.dumps(event)}\n\n"

            if event.get("status") in ("finished", "error"):
                break

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/file/{job_id}")
async def serve_file(job_id: str):
    job = get_job(job_id)
    if not job or job.status != JobStatus.FINISHED:
        return Response("File not found or not ready", status_code=404)

    path = get_file_path(job_id)
    if not path or not path.exists():
        return Response("File not found", status_code=404)

    media_type, _ = mimetypes.guess_type(str(path))
    return FileResponse(
        path=str(path),
        filename=path.name,
        media_type=media_type or "application/octet-stream",
        content_disposition_type="attachment",
    )


# ── Clip ──────────────────────────────────────────────────────────────────────

@app.post("/fetch")
async def fetch_for_clip(url: str = Form(...)):
    job = await start_download(url, Mode.CLIP)
    finished = job.status == JobStatus.FINISHED
    return JSONResponse({
        "job_id": job.job_id,
        "existing": finished,
        "filename": job.filename if finished else None,
    })


@app.get("/media/{job_id}/{filename}")
async def serve_media(job_id: str, filename: str):
    """Serve a downloaded video file for HTML5 in-browser playback."""
    path = get_file_path(job_id)
    if not path or not path.exists():
        return Response("Not found", status_code=404)

    media_type, _ = mimetypes.guess_type(str(path))
    return FileResponse(
        path=str(path),
        media_type=media_type or "video/mp4",
        content_disposition_type="inline",
    )


@app.post("/clip")
async def clip(job_id: str = Form(...), start: str = Form(...), end: str = Form(...)):
    try:
        clip_job = await clip_video(job_id, start, end)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"job_id": clip_job.job_id})
