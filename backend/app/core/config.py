"""
config.py  -  reads the backend settings from the .env file.

WHAT IT DOES:
    Loads the values we wrote in `.env` (see .env.example) and turns them
    into ONE typed Python object called `settings`. The rest of the backend
    never reads `.env` directly; it just does:

        from app.core.config import get_settings
        settings = get_settings()
        settings.max_upload_mb      # -> 25  (a real number, not text)

WHY THIS IS USEFUL:
    - If a value is missing, the default below is used.
    - If a value has the wrong type (e.g. MAX_UPLOAD_MB=abc), the app
      refuses to start and tells you why, instead of failing later.
    - Secret keys live in one place only.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """One field = one setting. Field name matches the .env name
    (not case sensitive): `max_upload_mb` <- MAX_UPLOAD_MB."""

    # ---- How to read the .env file ---------------------------------------
    model_config = SettingsConfigDict(
        env_file=".env",        # file to read (run the backend from /backend)
        env_file_encoding="utf-8",
        extra="ignore",         # ignore unknown names in .env instead of crashing
    )

    # ---- General ---------------------------------------------------------
    # "development" or "production". Used to hide /docs on the live server.
    app_env: str = "development"

    # ---- CORS ------------------------------------------------------------
    # Kept as ONE comma-separated string, exactly like in .env, e.g.
    # "http://localhost:3000,https://my-app.vercel.app".
    # (We split it into a list in the property below.)
    allowed_origins: str = "http://localhost:3000"

    # ---- Upload limits ---------------------------------------------------
    # Biggest accepted file, in megabytes.
    max_upload_mb: int = 25
    # Biggest image in pixels (blocks "decompression bomb" images).
    max_image_pixels: int = 100_000_000

    # ---- Rate limiting ---------------------------------------------------
    # Format "count/period", for example "20/minute".
    rate_limit: str = "20/minute"
    # How many proxies of OUR host stand in front of the app (see
    # core/client_ip.py). 0 = none (your PC): the X-Forwarded-For header is
    # ignored. 1 = Hugging Face Spaces. Wrong values let visitors fake their
    # IP (too high) or share one limit (too low).
    trusted_proxy_hops: int = 0

    # ---- Analyses at once (core/analysis_gate.py) -------------------------
    # How many images are analysed at the same time (2 = the 2 CPUs of the
    # free Hugging Face server). More uploads wait for a free slot.
    max_concurrent_analyses: int = 2
    # How long an upload may wait for a free slot before "503 busy".
    analysis_queue_wait_s: float = 20.0
    # Longest one analysis may take; checked before each tool starts.
    analysis_time_limit_s: float = 90.0

    # ---- Address lookup (Phase 5, location/nominatim.py) -----------------
    # Turns a photo's GPS position into an address with OpenStreetMap
    # Nominatim. Only ROUNDED coordinates are sent (about 100 m), never the
    # image. Set ADDRESS_LOOKUP_ENABLED=false to send nothing at all.
    address_lookup_enabled: bool = True
    # The public server allows 1 request a second and light use only. For a
    # busy site, point this at your own Nominatim (or a compatible service).
    nominatim_url: str = "https://nominatim.openstreetmap.org"
    # Nominatim's rules require a name that identifies the app.
    nominatim_user_agent: str = "NetraAI/0.1 (image forensics; address lookup for photo GPS)"

    # ---- Place detection with Gemini (Phase 5) ---------------------------
    # Google's AI reads the photo and OCR clues and guesses the place. ONLY on
    # the user's click; the image goes with its metadata removed. Empty key =
    # the "Ask AI where this is" button is hidden. Free keys: Google AI Studio.
    # Free tier: rate limits, and Google may use what is sent to improve its
    # products (the website tells the user before sending).
    gemini_api_key: str = ""
    # Google renames models: check the current free model in Google's Gemini
    # API docs when the client is written, and set it here.
    gemini_model: str = ""
    # false = never send anything to Gemini, even with a key.
    place_detection_enabled: bool = True

    # ---- Optional site-owner API keys -----------------------------------
    # Empty string = not configured. Features that need a key check for this.
    virustotal_api_key: str = ""
    nvd_api_key: str = ""

    # ---- Helper values (computed from the settings above) ----------------
    @property
    def is_production(self) -> bool:
        """True on the live server. Handy for `if settings.is_production:`."""
        return self.app_env.lower() == "production"

    @property
    def max_upload_bytes(self) -> int:
        """Upload limit in BYTES. Code that checks file sizes needs bytes,
        while .env is easier to write in megabytes."""
        return self.max_upload_mb * 1024 * 1024

    @property
    def origins_list(self) -> list[str]:
        """Turns "a,b" into ["a", "b"] for FastAPI's CORS setting.
        Strips spaces and skips empty items."""
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Create the Settings object ONCE and reuse it everywhere.
    `lru_cache` remembers the result, so .env is read only on the first call."""
    return Settings()
