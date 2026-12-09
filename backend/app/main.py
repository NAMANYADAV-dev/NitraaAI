"""
main.py  -  the ENTRY POINT of the NetraAI backend.

WHAT IT DOES:
    Creates the FastAPI application and switches on the protections every
    request goes through:
        1. CORS             - only OUR frontend website may call this API
        2. Rate limiting    - one IP can only send so many requests per minute
        3. Security headers - tells browsers to be strict with our responses
        4. Pillow limit     - global pixel limit against "decompression bombs"
    It also has one tiny route, GET /health, to check the server is alive.

HOW TO RUN (from the /backend folder, later):
    uv run uvicorn app.main:app --reload --no-proxy-headers
    (ALWAYS with --no-proxy-headers: otherwise uvicorn trusts X-Forwarded-For
    from 127.0.0.1 and swaps in whatever IP a visitor wrote, before
    core/client_ip.py can see the real one. The Dockerfile does the same.)
    then open  http://localhost:8000/health   and   http://localhost:8000/docs
"""

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image

from app.api.routes import analyze
from app.core.client_ip import client_key
from app.core.config import get_settings
from app.core.rate_limit import RateLimiter, RateLimitMiddleware

settings = get_settings()

# ---------------------------------------------------------------------------
# Global Pillow safety limit
# ---------------------------------------------------------------------------
# Pillow itself will refuse (or warn about) any image bigger than this many
# pixels. This is a second safety net on top of our own check in
# core/file_validation.py.
Image.MAX_IMAGE_PIXELS = settings.max_image_pixels

# ---------------------------------------------------------------------------
# Create the app
# ---------------------------------------------------------------------------
app = FastAPI(
    title="NetraAI API",
    description="Image forensics and cybersecurity intelligence",
    version="0.1.0",
    # On the live server we hide the auto-generated docs pages (/docs, /redoc)
    # so strangers cannot browse our API. On your PC they stay available.
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    openapi_url=None if settings.is_production else "/openapi.json",
)

# ---------------------------------------------------------------------------
# 2. Rate limiting  (core/rate_limit.py)
# ---------------------------------------------------------------------------
# Counts requests per visitor and answers "429 Too Many Requests" when the
# limit from .env (RATE_LIMIT, e.g. "20/minute") is passed - before the upload
# is even read. The visitor's REAL IP is read in core/client_ip.py: behind the
# host's proxy (TRUSTED_PROXY_HOPS) and in a way the visitor cannot fake.
# Added BEFORE CORS, so CORS wraps it and the browser can read a 429.
limiter = RateLimiter(settings.rate_limit, client_key)
app.state.limiter = limiter
app.add_middleware(RateLimitMiddleware, limiter=limiter)

# ---------------------------------------------------------------------------
# 1. CORS  (Cross-Origin Resource Sharing)
# ---------------------------------------------------------------------------
# The browser blocks a website from calling another website's API unless that
# API says "this website is allowed". We allow ONLY the addresses listed in
# ALLOWED_ORIGINS (.env): localhost while developing, your Vercel site later.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins_list,
    allow_methods=["GET", "POST"],  # we never need PUT/DELETE here
    allow_headers=["*"],            # includes our future X-AI-Key header
    allow_credentials=False,        # no cookies are used, so keep it off
)


# ---------------------------------------------------------------------------
# 3. Security headers  (added to EVERY response)
# ---------------------------------------------------------------------------
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    # Browser must trust the declared content type and never "guess" it.
    response.headers["X-Content-Type-Options"] = "nosniff"
    # Nobody may show our responses inside an <iframe> (anti-clickjacking).
    response.headers["X-Frame-Options"] = "DENY"
    # Do not leak our URL to other sites when a link is clicked.
    response.headers["Referrer-Policy"] = "no-referrer"
    # Analysis results are private. Do not let browsers/proxies cache them.
    response.headers["Cache-Control"] = "no-store"
    # This API only returns JSON, so it should never load scripts or images.
    # (Skipped in development because the /docs page needs scripts.)
    if settings.is_production:
        response.headers["Content-Security-Policy"] = "default-src 'none'"
    return response


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
# Plug in the endpoint groups. Each router lives in app/api/routes/.
# prefix="/api" makes analyze.py's "/analyze" become "/api/analyze".
app.include_router(analyze.router, prefix="/api")


@app.get("/health", tags=["system"])  # not rate-limited (core/rate_limit.py FREE_PATHS)
async def health() -> dict[str, str]:
    """Tiny check that the server is running. Returns {"status": "ok"}."""
    return {"status": "ok", "service": "netraai-backend", "env": settings.app_env}
