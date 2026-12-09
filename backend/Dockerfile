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
#   docker run --rm -p 8000:7860 -e APP_ENV=development -e ALLOWED_ORIGINS=http://localhost:3000 netraai-backend
#   (On Hugging Face: set ALLOWED_ORIGINS=https://your-app.vercel.app in the
#   Space's settings. The image runs as production, which refuses http://
#   and localhost origins and stops with a clear message if it is wrong.)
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
#   tesseract-ocr (+ -eng, -hin, -pan) - reads text in photos in English,
#                             Hindi and Punjabi (Phase 5, app/services/location/ocr.py)
# `--no-install-recommends` and deleting the apt lists keep the image small.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libmagic1 libimage-exiftool-perl \
       tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin tesseract-ocr-pan \
    && rm -rf /var/lib/apt/lists/*

# Stop the build if a text language is missing (OCR would quietly lose it).
RUN tesseract --version | head -1 \
    && langs="$(tesseract --list-langs 2>&1)" \
    && for l in eng hin pan; do echo "$langs" | grep -qx "$l" || { echo "tesseract language $l missing"; exit 1; }; done

# Safety check: exiftool reads untrusted uploads, and old versions had
# serious holes (12.23 and older: a crafted image could run code,
# CVE-2021-22204; fixed again in 12.38, CVE-2022-23935). Stop the build if
# the installed one is older than 12.38. Rebuilding the image picks up
# Debian's security updates.
RUN v="$(exiftool -ver)" && echo "exiftool $v" \
    && python -c "import sys; v = '$v'; sys.exit(0 if tuple(map(int, v.split('.')[:2])) >= (12, 38) else 'exiftool ' + v + ' is too old (need 12.38+)')"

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
# TRUSTED_PROXY_HOPS=1: Hugging Face's one proxy adds the visitor's real IP
# to X-Forwarded-For (read safely in app/core/client_ip.py).
ENV PATH="/app/.venv/bin:$PATH" \
    APP_ENV=production \
    PORT=7860 \
    TRUSTED_PROXY_HOPS=1

EXPOSE 7860

# Start the server.
#   --no-proxy-headers: uvicorn's own proxy handling with "*" trusts the FIRST
#   X-Forwarded-For entry, which the visitor can write themselves (fake IPs
#   would dodge the rate limit). app/core/client_ip.py reads it safely instead.
#   --no-access-log: no log line per request (it would store every visitor's
#   IP address in the host's logs). Errors are still logged, without
#   private data (app/core/errors.py).
#   --no-server-header: do not announce "uvicorn" in every reply.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --no-proxy-headers --no-access-log --no-server-header"]
