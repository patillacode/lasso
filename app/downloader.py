import asyncio
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional

import yt_dlp

from app.config import get_settings


class Mode(str, Enum):
    VIDEO = "video"
    AUDIO = "audio"
    CLIP = "clip"


class JobStatus(str, Enum):
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    PROCESSING = "processing"
    FINISHED = "finished"
    ERROR = "error"


@dataclass
class Job:
    job_id: str
    url: str
    mode: Mode
    status: JobStatus = JobStatus.QUEUED
    title: str = ""
    filename: str = ""
    created_at: float = field(default_factory=time.time)
    queue: asyncio.Queue = field(default_factory=asyncio.Queue)


# In-memory state
_jobs: dict[str, Job] = {}
_url_index: dict[tuple[str, Mode], str] = {}  # (url, mode) -> job_id for dedup
_semaphore: Optional[asyncio.Semaphore] = None


def _get_semaphore() -> asyncio.Semaphore:
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(get_settings().max_concurrent_downloads)
    return _semaphore


def get_job(job_id: str) -> Optional[Job]:
    return _jobs.get(job_id)


def find_existing_job(url: str, mode: Mode) -> Optional[Job]:
    """Return a valid non-expired job for this url+mode, or None."""
    job_id = _url_index.get((url, mode))
    if not job_id:
        return None
    job = _jobs.get(job_id)
    if not job:
        return None
    ttl = get_settings().file_ttl_minutes * 60
    if time.time() - job.created_at > ttl:
        _url_index.pop((url, mode), None)
        return None
    if job.status == JobStatus.ERROR:
        _url_index.pop((url, mode), None)
        return None
    return job


def _output_dir(job_id: str) -> Path:
    return Path(get_settings().download_dir) / job_id


def _find_output_file(job_id: str) -> Optional[Path]:
    d = _output_dir(job_id)
    if not d.exists():
        return None
    files = [f for f in d.iterdir() if f.is_file()]
    if not files:
        return None
    return files[0]


async def start_download(url: str, mode: Mode) -> Job:
    """Create a new download job or return a deduped existing one."""
    existing = find_existing_job(url, mode)
    if existing:
        return existing

    job_id = str(uuid.uuid4())
    job = Job(job_id=job_id, url=url, mode=mode)
    _jobs[job_id] = job
    _url_index[(url, mode)] = job_id

    asyncio.create_task(_run_download(job))
    return job


async def clip_video(source_job_id: str, start: str, end: str) -> Job:
    """Trim an already-fetched video and return a new clip job."""
    source_job = _jobs.get(source_job_id)
    if not source_job or source_job.status != JobStatus.FINISHED:
        raise ValueError("Source job not ready")

    source_file = _find_output_file(source_job_id)
    if not source_file:
        raise ValueError("Source file not found")

    clip_job_id = str(uuid.uuid4())
    clip_job = Job(job_id=clip_job_id, url=source_job.url, mode=Mode.CLIP)
    clip_job.title = f"{source_job.title} [clip {start}–{end}]"
    _jobs[clip_job_id] = clip_job

    asyncio.create_task(_run_clip(clip_job, source_file, start, end))
    return clip_job


async def _run_clip(job: Job, source_file: Path, start: str, end: str) -> None:
    out_dir = _output_dir(job.job_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "clip.mp4"

    job.status = JobStatus.PROCESSING
    await job.queue.put({"status": "processing", "message": "Clipping video..."})

    try:
        # asyncio.create_subprocess_exec takes args as a list — no shell injection risk
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-y",
            "-ss", start,
            "-to", end,
            "-i", str(source_file),
            "-c", "copy",
            str(out_file),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()
        if proc.returncode != 0:
            raise RuntimeError("ffmpeg exited with non-zero status")

        job.filename = out_file.name
        job.status = JobStatus.FINISHED
        await job.queue.put(
            {"status": "finished", "filename": job.filename, "job_id": job.job_id, "title": job.title}
        )
    except Exception as exc:
        job.status = JobStatus.ERROR
        await job.queue.put({"status": "error", "message": str(exc)})


async def _run_download(job: Job) -> None:
    settings = get_settings()
    out_dir = _output_dir(job.job_id)
    out_dir.mkdir(parents=True, exist_ok=True)

    loop = asyncio.get_event_loop()

    def progress_hook(d: dict) -> None:
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            percent = round(100 * downloaded / total, 1) if total else 0
            loop.call_soon_threadsafe(
                job.queue.put_nowait,
                {
                    "status": "downloading",
                    "percent": percent,
                    "speed": _fmt_speed(d.get("speed") or 0),
                    "eta": _fmt_eta(d.get("eta")),
                },
            )
        elif d["status"] == "finished":
            loop.call_soon_threadsafe(
                job.queue.put_nowait,
                {"status": "processing", "message": "Post-processing..."},
            )

    def postprocess_hook(d: dict) -> None:
        if d["status"] == "finished":
            info = d.get("info_dict", {})
            if not job.title:
                job.title = info.get("title", "")

    base_opts: dict = {
        "outtmpl": str(out_dir / "%(title)s.%(ext)s"),
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [progress_hook],
        "postprocessor_hooks": [postprocess_hook],
    }

    if settings.pot_provider_url:
        base_opts["extractor_args"] = {
            "youtubepot-bgutilhttp": {"base_url": [settings.pot_provider_url]}
        }

    if settings.cookies_file:
        base_opts["cookiefile"] = settings.cookies_file

    if job.mode in (Mode.VIDEO, Mode.CLIP):
        opts = {
            **base_opts,
            "format": (
                "bestvideo[vcodec^=avc][ext=mp4]+bestaudio[acodec^=mp4a][ext=m4a]"
                "/bestvideo[ext=mp4]+bestaudio[ext=m4a]"
                "/bestvideo+bestaudio/best"
            ),
            "merge_output_format": "mp4",
        }
    else:
        opts = {
            **base_opts,
            "format": "bestaudio/best",
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }
            ],
        }

    async with _get_semaphore():
        job.status = JobStatus.DOWNLOADING
        try:
            info = await asyncio.to_thread(_do_download, opts, job.url)
            if not job.title and info:
                job.title = info.get("title", "")
            out_file = _find_output_file(job.job_id)
            job.filename = out_file.name if out_file else ""
            job.status = JobStatus.FINISHED
            await job.queue.put(
                {
                    "status": "finished",
                    "filename": job.filename,
                    "job_id": job.job_id,
                    "title": job.title,
                }
            )
        except Exception as exc:
            job.status = JobStatus.ERROR
            await job.queue.put({"status": "error", "message": str(exc)})


def _do_download(opts: dict, url: str) -> Optional[dict]:
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.extract_info(url, download=True)


def get_file_path(job_id: str) -> Optional[Path]:
    return _find_output_file(job_id)


def expire_job(job_id: str) -> None:
    """Remove job from memory and delete its files."""
    job = _jobs.pop(job_id, None)
    if job:
        _url_index.pop((job.url, job.mode), None)
    out_dir = _output_dir(job_id)
    if out_dir.exists():
        for f in out_dir.iterdir():
            f.unlink(missing_ok=True)
        try:
            out_dir.rmdir()
        except OSError:
            pass


def all_jobs() -> list[Job]:
    return list(_jobs.values())


def _fmt_speed(bps: float) -> str:
    if not bps:
        return "—"
    if bps >= 1_000_000:
        return f"{bps / 1_000_000:.1f} MB/s"
    return f"{bps / 1_000:.0f} KB/s"


def _fmt_eta(seconds: Optional[int]) -> str:
    if seconds is None:
        return "—"
    m, s = divmod(int(seconds), 60)
    return f"{m}:{s:02d}"
