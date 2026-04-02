import asyncio
import time
from pathlib import Path

from app.config import get_settings
from app.downloader import all_jobs, expire_job


async def cleanup_loop() -> None:
    """Periodically expire jobs and delete their files."""
    while True:
        await asyncio.sleep(300)  # every 5 minutes
        _cleanup()


def _cleanup() -> None:
    settings = get_settings()
    ttl = settings.file_ttl_minutes * 60
    now = time.time()

    expired = [job for job in all_jobs() if now - job.created_at > ttl]
    for job in expired:
        expire_job(job.job_id)

    # Also sweep download_dir for any orphaned dirs not tracked in memory
    download_dir = Path(settings.download_dir)
    if not download_dir.exists():
        return
    known_ids = {job.job_id for job in all_jobs()}
    for entry in download_dir.iterdir():
        if entry.is_dir() and entry.name not in known_ids:
            mtime = entry.stat().st_mtime
            if now - mtime > ttl:
                for f in entry.iterdir():
                    f.unlink(missing_ok=True)
                try:
                    entry.rmdir()
                except OSError:
                    pass
