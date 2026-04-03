# lasso — development recipes
# Requires: just (https://github.com/casey/just)

set dotenv-load := true

# List available recipes
default:
    @just --list

# ── Local development ─────────────────────────────────────────────────────────

# Install dependencies and initialise .env from example (idempotent)
install:
    uv sync
    @[ -f .env ] || (cp .env.example .env && echo "Created .env — edit it before running.")

# Run the dev server with hot reload on port 8080
dev:
    uv run python -m uvicorn app.main:app --reload --port 8080

# ── Docker (local build) ──────────────────────────────────────────────────────

# Build the Docker image locally
build:
    docker build -t lasso .

# Build and run a single container from the local image (reads .env)
run: build
    mkdir -p downloads data && chown 1000:1000 data
    docker run --rm -p 8080:8080 \
        --env-file .env \
        -v "$(pwd)/downloads:${DOWNLOAD_DIR}" \
        -v "$(pwd)/data:/app/data" \
        lasso

# ── Docker Compose (published image) ─────────────────────────────────────────

# Pull the latest published image and start in the background
up:
    docker compose pull
    docker compose up -d

# Start in the foreground with live logs (no pull)
up-fg:
    docker compose up

# Stop and remove containers
down:
    docker compose down

# Pull the latest image and restart all containers
restart:
    docker compose pull
    docker compose up -d --force-recreate

# Tail container logs
logs:
    docker compose logs -f

# ── Releases ──────────────────────────────────────────────────────────────────

# Tag a new release and push it — triggers CI to publish :latest + :<version>
# Usage: just release 1.2.3
release version:
    git tag v{{ version }}
    git push origin v{{ version }}

# ── Cleanup ───────────────────────────────────────────────────────────────────

# Remove Python build artefacts and virtualenv
clean:
    rm -rf .venv dist build __pycache__ app/__pycache__ **/__pycache__

# Remove the local Docker image and all compose volumes
clean-docker:
    docker compose down -v
    docker rmi lasso 2>/dev/null || true
