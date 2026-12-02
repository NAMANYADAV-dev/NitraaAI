"""
analyze.py  -  the main upload endpoint:  POST /api/analyze

WHAT IT DOES:
    1. Receives an image uploaded by the user (multipart form field "file")
    2. Passes it through the security gate (core/file_validation.py)
    3. Builds and returns an `AnalysisResult` (schemas/analysis.py)

CURRENT STATE (Phase 1):
    No analysis tools exist yet, so `findings` is empty and the risk score is
    0. The endpoint still proves that upload -> validation -> response works
    end to end. In later phases each tool (ELA, metadata, stego ...) will be
    called from here and add its Findings to the list.

TRY IT (server running, from the /docs page or curl):
    curl -F "file=@photo.jpg" http://localhost:8000/api/analyze
"""

from fastapi import APIRouter, File, UploadFile

from app.core.file_validation import read_upload, validate_image
from app.schemas.analysis import AnalysisResult

# A router is a group of related endpoints. main.py plugs it into the app
# with the prefix "/api", so the full address is /api/analyze.
router = APIRouter(tags=["analysis"])


@router.post("/analyze", response_model=AnalysisResult)
async def analyze_image(
    # `File(...)` means this field is REQUIRED. FastAPI reads it from the
    # multipart form upload (this is why python-multipart is installed).
    file: UploadFile = File(..., description="The image to analyse"),
) -> AnalysisResult:
    # Step 1: read the bytes, stopping early if the file is too big (413).
    data = await read_upload(file)

    # Step 2: security gate. Raises 400 / 415 for bad files, otherwise gives
    # back the verified file info (real type, size, pixels, SHA-256).
    file_info = validate_image(data, filename=file.filename)

    # Step 3 (later phases): run every analysis tool on `data` and collect
    # their Findings here.

    # `risk_score` and `verdict` use their defaults (0 and "unchecked")
    # until the scoring engine is written.
    return AnalysisResult(file=file_info)
