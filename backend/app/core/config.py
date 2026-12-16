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
from urllib.parse import urlsplit

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def parse_origins(text: str, production: bool) -> list[str]:
    """Check and clean ALLOWED_ORIGINS ("a,b") into a list of origins.

    An origin is ONLY scheme + host (+ port): "https://my-app.vercel.app".
    The browser compares it letter by letter, so common slips are fixed
    ("https://My-App.vercel.app/" -> "https://my-app.vercel.app") and real
    mistakes stop the server at start-up with a clear message, instead of a
    website that silently cannot reach the backend - or a backend that
    accepts any website.

    Always refused: "*" or any wildcard (would let EVERY website use the
    API - note that anyone can publish a site on *.vercel.app), paths
    ("https://x.app/page"), anything not http/https.
    On the live server (production) also refused: http:// and localhost,
    and an empty list.
    """
    origins: list[str] = []
    for raw in text.split(","):
        item = raw.strip()
        if not item:
            continue
        if "*" in item:
            raise ValueError(f"ALLOWED_ORIGINS: wildcards are not allowed ({item!r}). List each website address.")
        parts = urlsplit(item)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError(f"ALLOWED_ORIGINS: {item!r} is not a website address like https://my-app.vercel.app")
        if parts.path not in ("", "/") or parts.query or parts.fragment or parts.username or parts.password:
            raise ValueError(f"ALLOWED_ORIGINS: {item!r} must be only the address, like https://my-app.vercel.app (no path)")
        try:
            port = parts.port
        except ValueError:
            raise ValueError(f"ALLOWED_ORIGINS: {item!r} has an invalid port") from None
        default_port = 443 if parts.scheme == "https" else 80
        origin = f"{parts.scheme}://{parts.hostname}" + (f":{port}" if port and port != default_port else "")
        if production:
            if parts.scheme != "https":
                raise ValueError(f"ALLOWED_ORIGINS: the live server only accepts https addresses ({item!r})")
            if parts.hostname in ("localhost", "127.0.0.1", "::1") or parts.hostname.endswith(".localhost"):
                raise ValueError(f"ALLOWED_ORIGINS: remove {item!r} on the live server (local addresses only)")
        if origin not in origins:
            origins.append(origin)
    if production and not origins:
        raise ValueError("ALLOWED_ORIGINS is empty: set it to your website address, e.g. https://my-app.vercel.app")
    return origins


class Settings(BaseSettings):
    """One field = one setting. Field name matches the .env name
    (not case sensitive): `max_upload_mb` <- MAX_UPLOAD_MB."""

    # ---- How to read the .env file ---------------------------------------
    model_config = SettingsConfigDict(
        env_file=".env",        # file to read (run the backend from /backend)
        env_file_encoding="utf-8",
        extra="ignore",         # ignore unknown names in .env instead of crashing
        # A bad setting stops the server with an error in the host's logs.
        # Never print the values given with it: they include API keys.
        hide_input_in_errors=True,
    )

    # ---- General ---------------------------------------------------------
    # "development" or "production". Used to hide /docs on the live server.
    app_env: str = "development"

    # ---- CORS ------------------------------------------------------------
    # The websites allowed to call this API from a browser. ONE
    # comma-separated string, exactly like in .env, e.g.
    # "http://localhost:3000" on your PC, "https://my-app.vercel.app" live.
    # Checked by parse_origins() above: a wrong value stops the server.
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
    analysis_queue_wait_s: float = 10.0
    # Longest one analysis may take; checked before each tool starts.
    # Wait + limit stay under the website's 60 s (lib/api-client.ts
    # ANALYSIS_WAIT_MS), so the server's own "took too long" arrives first.
    analysis_time_limit_s: float = 45.0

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

    # ---- Text in the photo: OCR (Phase 5, location/ocr.py) ---------------
    # Tesseract reads signs and boards on OUR server (nothing is sent out).
    ocr_enabled: bool = True
    # Path to the tesseract program. Empty = find it on PATH, or in
    # C:\Program Files\Tesseract-OCR on Windows.
    tesseract_cmd: str = ""
    # Tesseract language codes joined by "+". Only installed ones are used.
    # eng = English, hin = Hindi, pan = Punjabi (Gurmukhi).
    ocr_languages: str = "eng+hin+pan"
    # Longest time one OCR may take, in seconds.
    ocr_timeout_s: float = 20.0

    # ---- Place detection with Gemini (Phase 5) ---------------------------
    # Google's AI reads the photo and OCR clues and guesses the place. ONLY on
    # the user's click; the image goes with its metadata removed. Empty key =
    # the "Ask AI where this is" button is hidden. Free keys: Google AI Studio.
    # Free tier: rate limits, and Google may use what is sent to improve its
    # products (the website tells the user before sending).
    # SecretStr: printing or logging the settings shows "**********", never
    # the key. Code that calls Gemini reads it with .get_secret_value().
    gemini_api_key: SecretStr = SecretStr("")
    # Checked in Google's Gemini API docs on 2026-12-10: stable, free tier,
    # takes images, the fastest 3.5 model. Google renames models: when it
    # does, set GEMINI_MODEL to the new name. Empty = the button is hidden.
    gemini_model: str = "gemini-3.5-flash-lite"
    # ---- Which key does what (owner's decision 2026-12-16) ---------------
    # GEMINI_API_KEY (free): ONLY the phone jobs, automatic on every upload
    #   that names a phone: the phone lookup (launch, latest version) and
    #   the explanation of an old phone's known bugs. Gets text only, never
    #   the photo. Empty = those two turn off.
    # OPENAI_API_KEY (paid): ONLY "Ask AI where this is" (after the user's
    #   click: reads the photo and its signs, names the place; Wikipedia adds
    #   facts). Empty = that button is hidden. No key stands in for the other.
    # OpenAI bills per use: place_guess_* below also cap the bill.
    # SecretStr: hidden when printed or logged.
    openai_api_key: SecretStr = SecretStr("")
    # A model that reads images and gives JSON answers. gpt-5.6-luna: OpenAI's
    # cheapest current tier ($0.20 / $1.20 per 1M tokens, checked 2026-12-12),
    # chosen by the owner; gpt-5.4-mini may recognise more landmarks at ~4x
    # the price. OpenAI renames models: set OPENAI_MODEL when it does.
    openai_model: str = "gpt-5.6-luna"
    # false = never send anything to any AI (Gemini or OpenAI), even with a key.
    place_detection_enabled: bool = True
    # Extra limits for "Ask AI where this is" (api/routes/place_guess.py), on
    # top of RATE_LIMIT, because each one uses the free Gemini quota:
    # per visitor, and for the whole site together (format "count/period").
    place_guess_rate_limit: str = "5/minute"
    place_guess_site_limit: str = "200/day"
    # Phone/camera lookup (services/device/phone_lookup.py): runs with every
    # analysis that names a camera model; sends ONLY the make/model text to
    # Gemini (same key and model), no web search. Answers are kept 7 days
    # per model, so this limit counts only NEW models, for the whole site.
    device_lookup_enabled: bool = True
    device_lookup_daily_limit: int = 300
    # Plain-words explanation of an OLD phone's known bugs
    # (services/device/vuln_explain.py): automatic, Gemini key only, sends
    # the phone name, software version and the PUBLIC bug list (NVD/CISA),
    # never the photo. Kept 7 days per version; this caps NEW ones a day.
    # Switched off together with the device lookup (DEVICE_LOOKUP_ENABLED).
    vuln_explain_daily_limit: int = 300

    # ---- Photos of the AI-guessed place (location/place_photos.py) -------
    # After "Ask AI where this is", 2-3 photos of that place from Wikimedia
    # Commons (free, no key). Only the AI's guessed place name / estimated
    # position is sent, never the user's photo.
    place_photos_enabled: bool = True
    # Wikimedia's User-Agent policy needs contact info: a project URL or an
    # email of the site owner. EMPTY = the feature stays off (Wikimedia
    # blocks requests without it).
    wikimedia_contact: str = ""
    wikimedia_api_url: str = "https://commons.wikimedia.org/w/api.php"
    # Photo searches per visitor (POST /api/place-photos).
    place_photos_rate_limit: str = "10/minute"

    # ---- Wikipedia summary of the AI-guessed place (location/wikipedia.py)
    # Uses the same WIKIMEDIA_CONTACT; only the guessed name + city are sent.
    wikipedia_enabled: bool = True
    wikipedia_api_url: str = "https://en.wikipedia.org/w/api.php"
    place_summary_rate_limit: str = "10/minute"

    # ---- Optional site-owner API keys -----------------------------------
    # Empty = not configured. Features that need a key check for this.
    # SecretStr, like the Gemini key: hidden when printed or logged.
    # WHERE KEYS LIVE: backend/.env on your PC (never committed), and the
    # host's secret settings on the live server (Hugging Face: Space ->
    # Settings -> "Secrets"). Never in the frontend, never in NEXT_PUBLIC_.
    virustotal_api_key: SecretStr = SecretStr("")
    # "Check on VirusTotal" (Hashes tab, services/security/virustotal.py):
    # only the SHA-256 is sent, only on the visitor's click. The FREE
    # VirusTotal API allows 4 requests a minute and 500 a day per key and
    # must not be used commercially, so the whole site stays inside that.
    virustotal_enabled: bool = True
    virustotal_rate_limit: str = "4/minute"          # per visitor
    virustotal_site_minute_limit: str = "4/minute"   # whole site
    virustotal_site_daily_limit: str = "500/day"     # whole site

    # ---- Device intelligence: facts only (Phase 5c, services/device/) ----
    # Both run with every analysis whose photo names a phone or states its
    # software version. Nothing is guessed: no version in the photo = no
    # lookup (the user's rule, 2026-12-13).
    #
    # Support status (eol.py): does this phone model / iOS / Android version
    # still get security updates? We download endoflife.date's WHOLE list for
    # a product (e.g. every iPhone) and search it here, so NOTHING about the
    # photo is sent. Free, no key. Lists are kept 1 day.
    device_support_enabled: bool = True
    endoflife_api_url: str = "https://endoflife.date/api/v1/products/{product}"
    # Known security bugs (cves.py): NVD (NIST), with CISA's "actively
    # exploited" mark. Only the OS name + version text is sent ("iphone_os
    # 17.2.1"), never the photo or the phone model. Answers are kept 1 day.
    device_cves_enabled: bool = True
    nvd_api_url: str = "https://services.nvd.nist.gov/rest/json/cves/2.0"
    # Optional free key (nvd.nist.gov/developers/request-an-api-key): NVD then
    # allows 50 requests per 30 s instead of 5. Empty works, just with
    # "busy, try again" sooner on a busy site. SecretStr: hidden when logged.
    nvd_api_key: SecretStr = SecretStr("")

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
        """ALLOWED_ORIGINS as a clean list for FastAPI's CORS setting."""
        return parse_origins(self.allowed_origins, self.is_production)

    @model_validator(mode="after")
    def _check_origins(self) -> "Settings":
        # Check ALLOWED_ORIGINS as soon as the settings load (server start).
        parse_origins(self.allowed_origins, self.is_production)
        return self


@lru_cache
def get_settings() -> Settings:
    """Create the Settings object ONCE and reuse it everywhere.
    `lru_cache` remembers the result, so .env is read only on the first call."""
    return Settings()
