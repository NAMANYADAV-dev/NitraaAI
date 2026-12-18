"""
analyze.py  -  the main upload endpoint:  POST /api/analyze

WHAT IT DOES:
    1. Receives an image uploaded by the user (multipart form field "file")
    2. Passes it through the security gate (core/file_validation.py)
    3. Builds and returns an `AnalysisResult` (schemas/analysis.py)

TOOLS CONNECTED SO FAR:
    Phase 2: digest (hashes + extension check), metadata (EXIF),
             JPEG quality estimate, ELA (error level analysis),
             strings (readable text hidden in the bytes),
             hidden pixels (content under transparent pixels)
    Phase 3: thumbnail (does the EXIF preview match the picture?),
             noise (areas with unusually little sensor grain),
             copy-move (a part of the photo pasted elsewhere in it),
             JPEG ghosts (areas saved at a different quality before),
             histogram (comb of a brightness/contrast edit, clipping),
             luminance gradient (a view of light direction; no verdict),
             PCA (colour components; a view, no verdict),
             GPS from EXIF (map position, clock check) + its address,
             OCR (text in the photo, read on our own server)
    Phase 5b: phone lookup (which phone the EXIF make/model is, when it came
             out, its latest software; AI knowledge from Google Gemini,
             only the make/model TEXT is sent, never the image)
    Phase 5c: device facts, no AI and no guessing: the software version the
             photo states, support status (endoflife.date, nothing sent
             about the photo) and known bugs (NVD + CISA, only the version
             text is sent). Descriptions only: never scored.
    Provenance: app traces (WhatsApp, Facebook ... file names and notes;
             INFO only), C2PA Content Credentials (verified locally)
    Steganography: the LSB tests (stego.py) and six engines - Pixel
             (read bits out), Statistical (SPA, INFO only), Structure
             (blocks, carving), Frequency (JPEG DCT, JSteg), Payload (what
             each hidden piece is) and Metadata (data hidden inside the
             metadata fields)
    Each new tool is called in step 3 below: it adds its Findings to the
    shared list and stores its full result in its own field.
    Step 4 hands ALL findings to the score engine: sections.py (layer 1,
    a score per section) -> combiner.py (layer 2, the mix + confidence) ->
    scoring.py (layer 3, risk score, verdict, summary and reasons).

TRY IT (server running, from the /docs page or curl):
    curl -F "file=@photo.jpg" http://localhost:8000/api/analyze
"""

import asyncio

from fastapi import APIRouter, File, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.core.analysis_gate import Deadline, gate
from app.core.file_validation import read_upload, validate_image
from app.core.heif import browser_preview
from app.schemas.analysis import AnalysisResult, FileInfo
from app.services.device.cves import CveReport, find_cves
from app.services.device.eol import SupportInfo, check_support
from app.services.device.phone_lookup import lookup_device
from app.services.device.software_version import OsVersion, read_os_version
from app.services.device.vuln_explain import VulnExplanation, explain_vulnerabilities
from app.services.forensics.copy_move import analyze_copy_move
from app.services.forensics.digest import analyze_digest
from app.services.forensics.ela import analyze_ela
from app.services.forensics.heatmap import build_heatmap
from app.services.forensics.hidden_pixels import analyze_hidden_pixels
from app.services.forensics.histogram import analyze_histogram
from app.services.forensics.jpeg_ghost import analyze_jpeg_ghost
from app.services.forensics.jpeg_quality import analyze_jpeg_quality
from app.services.forensics.luminance_gradient import analyze_luminance_gradient
from app.services.forensics.pca import analyze_pca
from app.services.location.exif_gps import analyze_gps
from app.services.location.nominatim import lookup_address
from app.services.location.ocr import analyze_ocr
from app.services.forensics.metadata import analyze_metadata
from app.services.forensics.noise import analyze_noise
from app.services.forensics.stego import analyze_stego
from app.services.forensics.stego_pixel import analyze_stego_pixel
from app.services.forensics.stego_stats import analyze_stego_stats
from app.services.forensics.stego_structure import analyze_stego_structure
from app.services.forensics.stego_frequency import analyze_stego_frequency
from app.services.forensics.stego_metadata import analyze_stego_metadata
from app.services.forensics.stego_payload import analyze_stego_payload
from app.services.security.c2pa_check import analyze_c2pa
from app.services.forensics.strings import analyze_strings
from app.services.forensics.thumbnail import analyze_thumbnail
from app.services.device.date_check import check_photo_date
from app.services.forensics.service_traces import analyze_service_traces
from app.services.combiner import combine
from app.services.scoring import score_findings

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

    # Step 2b: wait for a free analysis slot (503 "busy" if none frees up),
    # then analyse within the time limit (core/analysis_gate.py). Bad files
    # were turned away above, so they never take a slot.
    async with gate.slot():
        return await _run_tools(data, file_info)


async def _run_tools(data: bytes, file_info: FileInfo) -> AnalysisResult:
    """Steps 3 and 4: every tool, then the score. Runs inside a slot."""
    result = AnalysisResult(file=file_info)
    deadline = Deadline()

    async def run(tool, *args):
        # Stop before the next tool once the time limit has passed (503).
        deadline.check()
        return await run_in_threadpool(tool, *args)

    # Step 3: run each analysis tool on the (now trusted) bytes.
    # Tools do heavy, blocking work. `run` (above) uses `run_in_threadpool`: a
    # worker thread, so the server can keep answering other visitors
    # (e.g. /health) while one image is being analysed.

    # Phase 2 - digest: MD5 / SHA-1 / SHA-256 and the extension check.
    # It needs the cleaned filename and the REAL type from the security gate.
    # A JPEG copy for the website, only for HEIC / TIFF (core/heif.py).
    result.preview = await run(browser_preview, data, file_info.mime_type)

    result.digest = await run(analyze_digest, data, file_info.filename, file_info.mime_type)
    result.findings.extend(result.digest.findings)

    # Phase 2 - metadata (EXIF): camera, software, dates, GPS.
    result.metadata = await run(analyze_metadata, data)
    result.findings.extend(result.metadata.findings)

    # Phase 5b - phone lookup: starts NOW and runs alongside the other tools
    # (it only waits for Google, so it needs no worker thread). Gets awaited
    # just before the score. Sends ONLY the make/model text, never the image.
    # Never raises; no model in the EXIF = "skipped" at once, nothing sent.
    device_task = asyncio.create_task(
        lookup_device(result.metadata.camera_make, result.metadata.camera_model)
    )
    # Phase 5c - device facts (no AI, no guessing). The software version is
    # read from the photo's own Software tag (instant, no thread). Then the
    # support status (endoflife.date) and known bugs (NVD) start NOW too and
    # run alongside the image tools, so they add (almost) no time.
    result.device_software = read_os_version(
        result.metadata.camera_make, result.metadata.camera_model, result.metadata.software
    )
    facts_task = asyncio.create_task(
        _device_facts(result.metadata.camera_make, result.metadata.camera_model, result.device_software)
    )
    try:
        await _run_forensic_tools(result, data, file_info, run, deadline)
        # Its answer is a description, not evidence: it adds no Findings and
        # never changes the score (the date check below is INFO, 0 points).
        result.device = await device_task
        # Photo dated before the phone came out? INFO only (an AI date).
        result.findings.extend(check_photo_date(result.metadata.taken_at, result.device))
        # Also descriptions only: an old phone does not make a photo fake.
        result.device_support, result.device_cves, result.device_vulns = await facts_task
    finally:
        # If a tool failed or the time limit hit (503), stop the lookups.
        for task in (device_task, facts_task):
            if not task.done():
                task.cancel()

    # Step 4: one overall answer from all findings together. Runs last, so
    # every tool's findings are in. Cheap (no image work), so no thread.
    # The score engine first (section scores + confidence), then the verdict
    # rules on top of it. `ran` tells the engine which tools ran, for coverage.
    # Phase 7: the forensic heatmap lays the four map tools on top of each
    # other; its regions (spots where 2+ tools agree) feed the engine's
    # same-region boost. Pure NumPy on small grids: milliseconds, no thread.
    heatmap = build_heatmap(
        {
            "ela": result.ela.grid if result.ela else None,
            "noise": result.noise.grid if result.noise else None,
            "copy-move": result.copy_move.grid if result.copy_move else None,
            "jpeg-ghost": result.jpeg_ghost.grid if result.jpeg_ghost else None,
        },
        _upright_size(result),
    )
    result.heatmap = heatmap
    combined = combine(result.findings, ran=tools_that_ran(result), regions=heatmap.regions)
    score = score_findings(result.findings, combined)
    result.score_breakdown = combined
    result.risk_score = score.risk_score
    result.verdict = score.verdict
    result.verdict_summary = score.summary
    result.verdict_reasons = score.reasons
    return result


def _upright_size(result: AnalysisResult) -> tuple[int, int]:
    """The photo's upright (width, height) as the map tools saw it; only the
    shape matters to the heatmap. (0, 0) when no map tool could read it."""
    for tool in (result.ela, result.noise, result.copy_move):
        if tool is not None and tool.analysed_width and tool.analysed_height:
            return tool.analysed_width, tool.analysed_height
    return 0, 0


# AnalysisResult field -> the tool name its findings carry. A field that is
# set means that tool ran. (Device facts are descriptions, not checks, so
# they are not listed: they belong to no score section.)
RESULT_TOOLS: dict[str, str] = {
    "digest": "digest",
    "metadata": "metadata",
    "jpeg_quality": "jpeg-quality",
    "service": "service",
    "c2pa": "c2pa",
    "ela": "ela",
    "strings": "strings",
    "hidden_pixels": "hidden-pixels",
    "stego": "stego",
    "stego_pixel": "stego-pixel",
    "stego_stats": "stego-statistical",
    "stego_structure": "stego-structure",
    "stego_frequency": "stego-frequency",
    "stego_payload": "stego-payload",
    "stego_metadata": "stego-metadata",
    "thumbnail": "thumbnail",
    "noise": "noise",
    "copy_move": "copy-move",
    "jpeg_ghost": "jpeg-ghost",
    "histogram": "histogram",
    "luminance_gradient": "gradient",
    "pca": "pca",
    "gps": "gps",
    "ocr": "ocr",
}


def tools_that_ran(result: AnalysisResult) -> list[str]:
    """Tool names of every tool whose result is filled in."""
    return [tool for field, tool in RESULT_TOOLS.items() if getattr(result, field) is not None]


# Longest the device facts may take in all. They run alongside the image
# tools, so usually they are done long before; NVD answers are big (7-10 MB)
# and may take a few seconds. After this, both are cancelled and say
# "unavailable"; the analysis still finishes normally.
DEVICE_FACTS_WAIT_S = 25.0


async def _device_facts(
    make: str | None, model: str | None, os_version: OsVersion | None
) -> tuple[SupportInfo, CveReport, VulnExplanation]:
    """Support status + known bugs (both at once), then - only for an old
    phone - Gemini's plain-words explanation of those bugs. Never raises."""
    try:
        support, cves = await asyncio.wait_for(
            asyncio.gather(check_support(make, model, os_version), find_cves(os_version)),
            timeout=DEVICE_FACTS_WAIT_S,
        )
    except asyncio.TimeoutError:
        slow = "The lookup took too long. Try again later."
        support, cves = SupportInfo(status="unavailable", reason=slow), CveReport(status="unavailable", reason=slow)
    # Needs the bug list, so it runs after. Has its own time limit; it
    # decides by itself when to skip (new phone, no bugs, no key).
    vulns = await explain_vulnerabilities(make, model, os_version, support, cves)
    return support, cves, vulns


async def _run_forensic_tools(result: AnalysisResult, data: bytes, file_info: FileInfo, run, deadline: Deadline) -> None:
    """The tools after metadata, in order. Each adds its findings."""

    # Phase 2 - JPEG quality: how hard the image was compressed when last
    # saved. (ELA, the next tool, will use this estimate.)
    result.jpeg_quality = await run(analyze_jpeg_quality, data)
    result.findings.extend(result.jpeg_quality.findings)

    # Service traces: did it pass through WhatsApp, Facebook, Telegram ...?
    # (file name, Meta's "FBMD" note, app sizes). INFO only, never scores.
    result.service = await run(
        analyze_service_traces, data, file_info.filename, file_info.width, file_info.height,
        result.metadata.has_exif, result.jpeg_quality.is_jpeg,
    )
    result.findings.extend(result.service.findings)

    # Phase 4 - Content Credentials (C2PA): the signed record of who made the
    # image (camera, app, AI) and what was done to it; verified here. Never
    # fetches anything from the internet, whatever the file points to.
    result.c2pa = await run(analyze_c2pa, data, file_info.mime_type, result.metadata.xmp.ai_source)
    result.findings.extend(result.c2pa.findings)

    # Phase 2 - ELA: re-save at quality 90 and look for areas that change
    # differently. Its hotspot findings carry a `marker`, which places the
    # numbered saffron tag on that spot of the image in the browser.
    result.ela = await run(analyze_ela, data)
    result.findings.extend(result.ela.findings)

    # Phase 2 - strings: readable text in the file's text blocks and after
    # the end of the image (code, addresses, hidden data). Uses the REAL type
    # to know how to walk the file's structure.
    result.strings = await run(analyze_strings, data, file_info.mime_type)
    result.findings.extend(result.strings.findings)

    # Phase 2 - hidden pixels: pictures kept in invisible (alpha = 0) pixels.
    # Does nothing for JPEGs, which have no transparency.
    result.hidden_pixels = await run(analyze_hidden_pixels, data)
    result.findings.extend(result.hidden_pixels.findings)

    # Phase 4 - stego: data hidden in the lowest bits of the pixels (bit
    # planes, chi-square, RS analysis). Lossless 8-bit files only; for JPEG
    # and palette images it only draws the bit planes and says why.
    result.stego = await run(analyze_stego, data)
    result.findings.extend(result.stego.findings)

    # Steganography engine 1 (Pixel): try to READ a file or message out of
    # those lowest bits (zsteg-style, our own NumPy). Same files as stego.
    result.stego_pixel = await run(analyze_stego_pixel, data)
    result.findings.extend(result.stego_pixel.findings)

    # Steganography engine 2 (Statistical): SPA, the RS + SPA mix and a ±1
    # test on the same rows stego used. INFO only (a second opinion).
    result.stego_stats = await run(analyze_stego_stats, data, result.stego)
    result.findings.extend(result.stego_stats.findings)

    # Steganography engine 3 (Structure): walk the PNG chunks / JPEG
    # segments, check checksums and gaps, carve hidden files (binwalk-style).
    result.stego_structure = await run(analyze_stego_structure, data)
    result.findings.extend(result.stego_structure.findings)

    # Steganography engine 4 (Frequency): JPEG only. Data in the stored DCT
    # numbers (JSteg chi-square; the F5 estimate is shown only).
    result.stego_frequency = await run(analyze_stego_frequency, data)
    result.findings.extend(result.stego_frequency.findings)

    # Steganography engine 5 (Payload): what each hidden piece the Structure
    # and Pixel engines found actually is. Runs after both.
    result.stego_payload = await run(analyze_stego_payload, data, result.stego_structure, result.stego_pixel)
    result.findings.extend(result.stego_payload.findings)

    # Steganography engine 6 (Metadata): data hidden INSIDE the metadata
    # fields (base64 / hex blocks, random text, text after the zero byte,
    # oversize fields) in EXIF, XMP, IPTC, JPEG comments and PNG text.
    result.stego_metadata = await run(analyze_stego_metadata, data)
    result.findings.extend(result.stego_metadata.findings)

    # Phase 3 - thumbnail: the small preview the camera stored in EXIF,
    # compared with the picture. A mismatch shows the photo before an edit.
    result.thumbnail = await run(analyze_thumbnail, data)
    result.findings.extend(result.thumbnail.findings)

    # Phase 3 - noise: the sensor's grain should be even across the photo.
    # Smooth islands (healed, blurred, pasted) get markers, like ELA's.
    result.noise = await run(analyze_noise, data)
    result.findings.extend(result.noise.findings)

    # Phase 3 - copy-move: a part of the photo that appears twice (clone
    # stamp, pasted copy). The slowest tool (about 1-4 s), so it runs in a
    # thread like the others and the server stays free for other uploads.
    result.copy_move = await run(analyze_copy_move, data)
    result.findings.extend(result.copy_move.findings)

    # Phase 3 - JPEG ghosts: re-saves the photo at many qualities to see
    # whether some area was saved at a different quality before the rest.
    # JPEGs only; other formats return quietly with no findings.
    result.jpeg_ghost = await run(analyze_jpeg_ghost, data)
    result.findings.extend(result.jpeg_ghost.findings)

    # Phase 3 - histogram: the brightness counts for the chart, and the
    # "comb" a brightness/contrast edit leaves (lossless files only: JPEG
    # saving hides it, and the tool says so).
    result.histogram = await run(analyze_histogram, data)
    result.findings.extend(result.histogram.findings)

    # Phase 3 - luminance gradient: a picture of which way the light falls,
    # for the user to look at. A view only: its note is INFO and it is NOT
    # an editing tool in scoring, so it never changes the verdict.
    result.luminance_gradient = await run(analyze_luminance_gradient, data)
    result.findings.extend(result.luminance_gradient.findings)

    # Phase 3 - PCA: the photo's colours split into three components, where
    # a pasted or recoloured area can show as a patch that does not match.
    # A view only, like the gradient: INFO note, not an editing tool.
    result.pca = await run(analyze_pca, data)
    result.findings.extend(result.pca.findings)

    # Phase 5 - GPS from EXIF: the position for the map, and whether the
    # GPS clock agrees with the camera clock. Then the address, only when
    # there is a real position: OpenStreetMap Nominatim gets the position
    # ROUNDED to about 100 m (never the image). It never raises and gives
    # up after 5 s, so a slow or down Nominatim cannot break the analysis.
    result.gps = await run(analyze_gps, data)
    if result.gps.latitude is not None and result.gps.longitude is not None:
        deadline.check()
        result.gps.address = await lookup_address(result.gps.latitude, result.gps.longitude)
    result.findings.extend(result.gps.findings)

    # Phase 5 - OCR: the text in the photo (shop signs, road signs, boards)
    # in English, Hindi and Punjabi, read by Tesseract on THIS server
    # (nothing is sent out). A clue to the place, for the Location tab and
    # later the AI place guess. INFO only, not an editing tool in scoring.
    # Never raises: not installed / too slow just becomes its status.
    result.ocr = await run(analyze_ocr, data)
    result.findings.extend(result.ocr.findings)
