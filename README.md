# lasso

A self-hosted web UI for downloading videos and audio from YouTube and hundreds of other sites — powered by [yt-dlp](https://github.com/yt-dlp/yt-dlp).

---

## Features

- **Download video** — best available quality, merged with ffmpeg
- **Download audio** — extracted as MP3 at 192 kbps
- **Clip** — fetch a video, preview it in-browser, set start/end times, download the trimmed clip
- **Session dashboard** — tracks your downloads for the current session with TTL countdown
- **Deduplication** — re-submitting the same URL skips re-downloading
- **Password protection** — optional single-password login gate
- **Auto-cleanup** — temporary files removed after a configurable TTL (default 30 min)
- **Non-root Docker container** — safe to self-host

---

## Quick start (one command)

```bash
docker run -p 8080:8080 \
  -e APP_PASSWORD=secret \
  -e SECRET_KEY=$(openssl rand -hex 32) \
  -v lasso-downloads:/tmp/ytdl \
  lasso
```

Open [http://localhost:8080](http://localhost:8080), log in with the password you set, and start downloading.

> No password prompt? Set `PASSWORD_PROTECTED=false` to skip the login gate entirely.

---

## Self-hosting with Docker Compose

**1. Clone and set up your environment**

```bash
git clone <this-repo>
cd lasso
cp .env.example .env
```

**2. Edit `.env`**

```env
PASSWORD_PROTECTED=true
APP_PASSWORD=your-strong-password-here
SECRET_KEY=run-openssl-rand-hex-32-and-paste-here
```

**3. Start**

```bash
docker compose up -d
```

Open [http://localhost:8080](http://localhost:8080).

**4. Update**

```bash
docker compose down
git pull
docker compose up -d --build
```

---

## Local development

**Requirements:** Python 3.12+, [uv](https://docs.astral.sh/uv/), ffmpeg

```bash
git clone <this-repo>
cd lasso
cp .env.example .env        # edit .env as needed
uv sync                     # install dependencies
uv run uvicorn app.main:app --reload
```

Open [http://localhost:8080](http://localhost:8080).

---

## Environment variables

| Variable | Default | Description |
|---|---|---|
| `PASSWORD_PROTECTED` | `true` | Enable the login gate |
| `APP_PASSWORD` | *(required if protected)* | Login password |
| `SECRET_KEY` | `change-me-in-production` | Signs session cookies — use a long random value in production |
| `DOWNLOAD_DIR` | `/tmp/ytdl` | Where temp files are stored |
| `MAX_CONCURRENT_DOWNLOADS` | `2` | Max parallel yt-dlp processes |
| `FILE_TTL_MINUTES` | `30` | Minutes before files are auto-deleted |
| `PORT` | `8080` | HTTP listen port |

Generate a secure `SECRET_KEY`:

```bash
openssl rand -hex 32
```

---

## Recipes (just)

If you have [just](https://github.com/casey/just) installed:

```bash
just dev          # run dev server with hot reload
just build        # build Docker image
just up           # docker compose up -d
just down         # docker compose down
just logs         # tail container logs
just restart      # rebuild + restart containers
just clean        # remove Python build artefacts
just clean-docker # remove image and volumes
```

---

## Supported sites

lasso uses yt-dlp under the hood, which supports 1,000+ sites including YouTube, Twitter/X, Instagram, Vimeo, SoundCloud, Twitch, and many more.

Full list: [yt-dlp supported sites](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md)

---

## Notes

- Temporary files live in `DOWNLOAD_DIR` and are deleted after `FILE_TTL_MINUTES` minutes. The UI reminds you of this.
- The session dashboard is stored in your browser's `sessionStorage` — it clears when you close the tab.
- Clipping uses ffmpeg's `-c copy` mode (no re-encode), so it's near-instant for most formats.
- This tool is intended for personal use. Respect copyright law and terms of service of the sites you download from.
