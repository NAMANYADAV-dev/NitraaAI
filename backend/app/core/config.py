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

    # ---- Optional site-owner API keys -----------------------------------
    # Empty string = not configured. Features that need a key check for this.
    google_vision_api_key: str = ""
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
