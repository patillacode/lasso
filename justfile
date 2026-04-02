# lasso — development recipes
# Requires: just (https://github.com/casey/just)

# Default: list available recipes
default:
    @just --list

# ── Local development ─────────────────────────────────────────────────────────

# Run the dev server with hot reload
dev:
    uv run python -m uvicorn app.main:app --reload --port 8080

# First-time setup: install dependencies and create .env from example
install:
    uv sync
    @[ -f .env ] || (cp .env.example .env && echo "Created .env — edit it before running.")

# ── Docker ────────────────────────────────────────────────────────────────────

# Build the Docker image
build:
    docker build -t lasso .

# Run a single container (quick test — reads from .env if present)
run: build
    docker run --rm -p 8080:8080 \
        --env-file .env \
        -v lasso-downloads:/tmp/ytdl \
        lasso

# Start with Docker Compose (detached)
up:
    docker compose up -d

# Start with Docker Compose (foreground, with live logs)
up-fg:
    docker compose up

# Stop and remove containers
down:
    docker compose down

# Tail logs
logs:
    docker compose logs -f

# Rebuild image and restart
restart: build
    docker compose up -d --force-recreate

# ── Cleanup ───────────────────────────────────────────────────────────────────

# Remove Python build artefacts
clean:
    rm -rf .venv dist build __pycache__ app/__pycache__ **/__pycache__

# Remove Docker image and volumes
clean-docker:
    docker compose down -v
    docker rmi lasso 2>/dev/null || true
