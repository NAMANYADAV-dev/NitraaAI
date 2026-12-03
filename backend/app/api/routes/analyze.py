"""
analyze.py  -  the main upload endpoint:  POST /api/analyze

WHAT IT DOES:
    1. Receives an image uploaded by the user (multipart form field "file")
    2. Passes it through the security gate (core/file_validation.py)
    3. Builds and returns an `AnalysisResult` (schemas/analysis.py)

TOOLS CONNECTED SO FAR:
    Phase 2: digest (hashes + extension check), metadata (EXIF)
    Each new tool is called in step 3 below: it adds its Findings to the
    shared list and stores its full result in its own field.
    The risk score and verdict stay at their defaults (0, "unchecked") until
    the scoring engine is written.

TRY IT (server running, from the /docs page or curl):
    curl -F "file=@photo.jpg" http://localhost:8000/api/analyze
"""

from fastapi import APIRouter, File, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.core.file_validation import read_upload, validate_image
from app.schemas.analysis import AnalysisResult
from app.services.forensics.digest import analyze_digest
from app.services.forensics.metadata import analyze_metadata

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

    result = AnalysisResult(file=file_info)

    # Step 3: run each analysis tool on the (now trusted) bytes.
    # Tools do heavy, blocking work. `run_in_threadpool` runs them on a
    # worker thread, so the server can keep answering other visitors
    # (e.g. /health) while one image is being analysed.

    # Phase 2 - digest: MD5 / SHA-1 / SHA-256 and the extension check.
    # It needs the cleaned filename and the REAL type from the security gate.
    result.digest = await run_in_threadpool(analyze_digest, data, file_info.filename, file_info.mime_type)
    result.findings.extend(result.digest.findings)

    # Phase 2 - metadata (EXIF): camera, software, dates, GPS.
    result.metadata = await run_in_threadpool(analyze_metadata, data)
    result.findings.extend(result.metadata.findings)

    # `risk_score` and `verdict` keep their defaults (0 and "unchecked")
    # until the scoring engine is written.
    return result
