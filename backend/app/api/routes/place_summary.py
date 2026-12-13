"""
place_summary.py  -  POST /api/place-summary: Wikipedia about the AI-guessed place.

After "Ask AI where this is" shows a guess, the website sends back the
guess's place name, city and estimated position. ONLY the name and city go
on to Wikipedia (services/location/wikipedia.py); the position stays here
and is used to say how far Wikipedia's position for the article is from the
guess (a wrong article is usually far away). The privacy page says so
(#place-summary).

Checks: the global limit, then PLACE_SUMMARY_RATE_LIMIT per visitor (429
with Retry-After); short texts and positions on the globe (422).
"""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.client_ip import client_key
from app.core.config import get_settings
from app.core.rate_limit import RateLimiter
from app.services.location.wikipedia import PlaceSummary, find_place_summary

router = APIRouter(tags=["location"])

visitor_limiter = RateLimiter(get_settings().place_summary_rate_limit, client_key)


class PlaceSummaryRequest(BaseModel):
    place_name: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, max_length=200)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)


@router.post("/place-summary", response_model=PlaceSummary)
async def place_summary(request: Request, body: PlaceSummaryRequest) -> PlaceSummary:
    allowed, retry_after = visitor_limiter.allow(request)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many Wikipedia lookups. Please wait a minute and try again.",
            headers={"Retry-After": str(retry_after)},
        )
    return await find_place_summary(body.place_name, body.city, body.latitude, body.longitude)
