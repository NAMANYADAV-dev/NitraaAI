"""
compare.py  -  POST /api/compare: compare two images.

WHAT IT DOES:
    Takes two uploads (form fields "first" and "second"), passes EACH through
    the same security gate as /api/analyze (size limit, real type, pixel
    limit), waits for a free analysis slot, and returns a CompareResult
    (services/forensics/compare.py): identical files? the same picture?
    which areas changed? the two files' facts side by side.

    Nothing is sent anywhere. The site-wide rate limit counts this endpoint
    like any other.

TRY IT:
    curl -F "first=@a.jpg" -F "second=@b.jpg" http://localhost:8000/api/compare
"""

from fastapi import APIRouter, File, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.core.analysis_gate import gate
from app.core.file_validation import read_upload, validate_image
from app.services.forensics.compare import CompareResult, compare_images

router = APIRouter(tags=["analysis"])


@router.post("/compare", response_model=CompareResult)
async def compare(
    first: UploadFile = File(..., description="The first image"),
    second: UploadFile = File(..., description="The image to compare it with"),
) -> CompareResult:
    first_data = await read_upload(first)
    first_info = validate_image(first_data, filename=first.filename)
    second_data = await read_upload(second)
    second_info = validate_image(second_data, filename=second.filename)

    async with gate.slot():
        return await run_in_threadpool(
            compare_images, first_data, second_data, first_info.sha256, second_info.sha256,
            first_info.format, second_info.format,
        )
