"""
place_photos.py  -  POST /api/place-photos: photos of the AI-guessed place.

WHAT IT DOES:
    After "Ask AI where this is" shows a guess, the website sends back ONLY
    the guess's place name, city and estimated position, and gets up to 3
    freely licensed photos of that place from Wikimedia Commons
    (services/location/place_photos.py: cleaning, User-Agent with
    WIKIMEDIA_CONTACT, request spacing, one-day cache). No photo, GPS or file
    of the visitor is involved: the privacy page says so (#place-photos).

THE CHECKS:
    1. The global limit (every route), then PLACE_PHOTOS_RATE_LIMIT per
       visitor (10 a minute): 429 with Retry-After.
    2. The body: short texts only, positions inside the globe (422 if not).
    3. find_place_photos(): never raises; "disabled" when switched off or
       no WIKIMEDIA_CONTACT is set.

TRY IT:
    curl -X POST -H "Content-Type: application/json" \\
         -d '{"place_name": "Golden Temple", "city": "Amritsar"}' http://localhost:8000/api/place-photos
"""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.client_ip import client_key
from app.core.config import get_settings
from app.core.rate_limit import RateLimiter
from app.services.location.place_photos import PlacePhotos, find_place_photos

router = APIRouter(tags=["location"])

visitor_limiter = RateLimiter(get_settings().place_photos_rate_limit, client_key)


class PlacePhotosRequest(BaseModel):
    place_name: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, max_length=200)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)


@router.post("/place-photos", response_model=PlacePhotos)
async def place_photos(request: Request, body: PlacePhotosRequest) -> PlacePhotos:
    allowed, retry_after = visitor_limiter.allow(request)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many photo searches. Please wait a minute and try again.",
            headers={"Retry-After": str(retry_after)},
        )
    return await find_place_photos(body.place_name, body.city, body.latitude, body.longitude)
