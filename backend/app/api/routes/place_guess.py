"""
place_guess.py  -  "Ask AI where this is":
    POST /api/place-guess             the AI's guess for one photo
    GET  /api/place-guess/available   should the website show the button?

WHAT IT DOES:
    The user presses "Ask AI where this is" in the Location tab, after the
    website has shown the privacy warning. The browser then sends:
        file      the same photo again (our server kept nothing from the
                  analysis, so it must come again)
        ocr_text  optional: the lines our OCR found, one per line (the
                  website already has them from /api/analyze)
    and gets back a PlaceGuess (services/location/gemini.py). Problems on
    Google's side (busy, blocked, down) come back as its `status` with a
    200, so the website shows one calm message; only OUR checks give errors.

THE CHECKS, IN ORDER:
    1. The global limit (RATE_LIMIT, core/rate_limit.py) - every route.
    2. The upload is read with the size limit (413) and passes the same
       security gate as /api/analyze (400 / 415): bad files never reach
       Gemini. The file name is not used and never sent.
    3. Gemini switched off or not set up -> status "disabled", and no
       limit below is used up.
    4. This route's own limits, because each guess uses the free Gemini
       quota: PLACE_GUESS_RATE_LIMIT per visitor (5 a minute) and
       PLACE_GUESS_SITE_LIMIT for everyone together (200 a day). Over
       either -> 429 with Retry-After. The site limit is only counted for
       requests that passed the visitor limit, so one visitor cannot use it
       up with refused requests.
    5. guess_place(): never raises, waits at most 30 s.

OCR TEXT IS UNTRUSTED:
    Anyone can send any text here, so it is treated exactly like text read
    from a photo: limited in size (422 if over OCR_TEXT_MAX), cleaned, and
    sent to Gemini marked as data (gemini.py), never as instructions.

PRIVACY (frontend/src/app/privacy/page.tsx promises this):
    Nothing is stored or logged: not the photo, not the text, not the answer.

TRY IT (server running, a key in backend/.env):
    curl -F "file=@photo.jpg" -F "ocr_text=GOLDEN TEMPLE ROAD" http://localhost:8000/api/place-guess
"""

from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel

from app.core.client_ip import client_key
from app.core.config import get_settings
from app.core.file_validation import read_upload, validate_image
from app.core.rate_limit import RateLimiter
from app.core.user_keys import visitor_key
from app.services.location import gemini
from app.services.location.gemini import PlaceGuess

OCR_TEXT_MAX = 8000           # characters accepted in the ocr_text field

router = APIRouter(tags=["location"])

_settings = get_settings()
# Counts live in memory, like core/rate_limit.py (one server process).
visitor_limiter = RateLimiter(_settings.place_guess_rate_limit, client_key)
site_limiter = RateLimiter(_settings.place_guess_site_limit, lambda _request: "whole-site")


class PlaceGuessAvailability(BaseModel):
    available: bool
    # Which company the photo copy would go to, so the website can name it
    # BEFORE the user agrees: "openai" (the owner's paid key) or "gemini".
    provider: Literal["openai", "gemini"] | None = None


@router.get("/place-guess/available", response_model=PlaceGuessAvailability)
async def place_guess_available() -> PlaceGuessAvailability:
    """Whether "Ask AI where this is" can run on this server (a key and a
    model are set and it is switched on). Says nothing about the key."""
    which = gemini.provider()
    return PlaceGuessAvailability(available=which is not None, provider=which)


def _check_limit(limiter: RateLimiter, request: Request, message: str) -> None:
    allowed, retry_after = limiter.allow(request)
    if not allowed:
        raise HTTPException(status_code=429, detail=message, headers={"Retry-After": str(retry_after)})


@router.post("/place-guess", response_model=PlaceGuess)
async def place_guess(
    request: Request,
    file: Annotated[UploadFile, File(description="The same photo that was analysed")],
    ocr_text: Annotated[str, Form(max_length=OCR_TEXT_MAX, description="Lines our OCR read, one per line")] = "",
) -> PlaceGuess:
    # Step 2: size limit, then the same security gate as /api/analyze.
    data = await read_upload(file)
    validate_image(data, filename=None)

    # Step 3: not set up -> say so, without using up any limit.
    if not gemini.is_available():
        return await gemini.guess_place(data)              # status "disabled", sends nothing

    # Step 4: this route's own limits (the free Gemini quota).
    _check_limit(visitor_limiter, request,
                 "You asked the AI many times in a short while. Please wait a minute and try again.")
    if not visitor_key("openai"):          # the visitor's own key does not use the site's daily budget
        _check_limit(site_limiter, request,
                     "The AI place guess has reached today's limit for this site. Please try again tomorrow.")

    # Step 5: the guess. Never raises; Google's problems come back as its status.
    return await gemini.guess_place(data, ocr_text.splitlines())
