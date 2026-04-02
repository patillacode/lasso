FROM python:3.12-slim

# Install ffmpeg (needed for yt-dlp post-processing and clipping)
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Install uv
RUN pip install --no-cache-dir uv

# Create non-root user
RUN useradd -m -u 1000 lasso

WORKDIR /app

# Install dependencies first (layer cache)
COPY pyproject.toml uv.lock* ./
RUN uv sync --no-dev --frozen --no-editable

# Copy application
COPY app/ ./app/

# Temp download dir
RUN mkdir -p /tmp/ytdl && chown lasso:lasso /tmp/ytdl

USER lasso

EXPOSE 8080

CMD ["uv", "run", "--no-dev", "python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
