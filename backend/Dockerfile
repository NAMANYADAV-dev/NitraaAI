# =====================================================================
# Dockerfile  -  how to build the NetraAI backend as a container image.
#
# WHAT IT DOES:
#   Builds a small Linux box that has Python, our libraries and the system
#   tools the backend needs, then starts the FastAPI server in it.
#   The same image runs on your PC (Docker Desktop) and on the free host
#   (Hugging Face Spaces, Render, Fly.io ...).
#
# BUILD AND RUN (from the /backend folder):
#   docker build -t netraai-backend .
#   docker run --rm -p 8000:7860 -e ALLOWED_ORIGINS=http://localhost:3000 netraai-backend
#   then open http://localhost:8000/health
# =====================================================================

# Small official Python image (Debian Linux without extras).
FROM python:3.12-slim

# Python settings for containers:
#   PYTHONDONTWRITEBYTECODE - do not write .pyc files at run time
#   PYTHONUNBUFFERED        - print logs immediately (no buffering)
#   UV_COMPILE_BYTECODE     - pre-compile at build time instead (faster start)
#   UV_LINK_MODE=copy       - copy files instead of linking (works everywhere)
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

# System tools the backend needs:
#   libmagic1               - used by python-magic to detect the REAL file type
#   libimage-exiftool-perl  - the exiftool program, for full metadata (Phase 2)
# `--no-install-recommends` and deleting the apt lists keep the image small.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libmagic1 libimage-exiftool-perl \
    && rm -rf /var/lib/apt/lists/*

# The `uv` tool, copied from its official image (same tool as on your PC).
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv

# Run as a normal user, NOT root. If an uploaded file ever exploited a bug,
# it could not take over the whole container. (Hugging Face expects uid 1000.)
RUN useradd --create-home --uid 1000 app

WORKDIR /app

# Install the libraries FIRST, using only the two dependency files. Docker
# caches this step, so changing our code later does not reinstall everything.
#   --frozen  : use exactly the versions in uv.lock
#   --no-dev  : skip pytest and other development-only tools
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

# Now copy our own code. (Tests, .env and .venv are excluded by .dockerignore.)
COPY app ./app

USER app

# Use the libraries uv installed in /app/.venv. Production mode hides /docs.
# Hugging Face Spaces sends traffic to port 7860; other hosts can set PORT.
ENV PATH="/app/.venv/bin:$PATH" \
    APP_ENV=production \
    PORT=7860

EXPOSE 7860

# Start the server.
#   --proxy-headers / --forwarded-allow-ips: free hosts put a proxy in front
#   of the app. These make uvicorn read the visitor's REAL IP from the proxy,
#   so rate limiting counts each visitor separately instead of everyone as
#   the proxy's single IP.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
