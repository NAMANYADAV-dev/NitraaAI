"""
analysis.py  -  the COMBINED result for one analysed image.

WHAT IT DOES:
    Defines `AnalysisResult`: the single object the backend sends back
    after analysing an image. It holds:
        - basic file info          (FileInfo)
        - every finding from every tool   (list of Finding, see finding.py)
        - one overall risk score   (0-100)
        - one overall verdict      (Verdict)
        - the score engine's breakdown: one Σ score per section and a
          confidence level (CombinedScore, see services/combiner.py)

HOW IT IS USED:
    POST /api/analyze  ->  returns an AnalysisResult
    The frontend dashboard shows it; the PDF report prints it.

NOTE:
    The risk score and verdict are NOT calculated here. This file only
    describes their shape. services/scoring.py fills them in from the
    findings, together with a one-line summary and the deciding reasons.
"""

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field

from app.schemas.finding import Finding
from app.services.combiner import CombinedScore
from app.services.device.cves import CveReport
from app.services.device.eol import SupportInfo
from app.services.device.phone_lookup import DeviceInfo
from app.services.device.software_version import OsVersion
from app.services.device.vuln_explain import VulnExplanation
from app.services.forensics.copy_move import CopyMoveResult
from app.services.forensics.service_traces import ServiceTracesResult
from app.services.forensics.digest import DigestResult
from app.services.forensics.ela import ElaResult
from app.services.forensics.heatmap import HeatmapResult
from app.services.forensics.hidden_pixels import HiddenPixelsResult
from app.services.forensics.histogram import HistogramResult
from app.services.forensics.jpeg_ghost import JpegGhostResult
from app.services.forensics.jpeg_quality import JpegQualityResult
from app.services.forensics.luminance_gradient import LuminanceGradientResult
from app.services.forensics.pca import PcaResult
from app.services.location.exif_gps import GpsResult
from app.services.location.ocr import OcrResult
from app.services.forensics.metadata import MetadataResult
from app.services.forensics.noise import NoiseResult
from app.services.forensics.stego import StegoResult
from app.services.forensics.stego_pixel import StegoPixelResult
from app.services.forensics.stego_stats import StegoStatsResult
from app.services.forensics.stego_structure import StegoStructureResult
from app.services.forensics.stego_frequency import StegoFrequencyResult
from app.services.forensics.stego_metadata import StegoMetadataResult
from app.services.forensics.stego_payload import StegoPayloadResult
from app.services.security.c2pa_check import C2paResult
from app.services.forensics.strings import StringsResult
from app.services.forensics.thumbnail import ThumbnailResult


class Verdict(str, Enum):
    """The overall conclusion shown to the user as one big label."""

    # Not enough checks have run to give an overall verdict. This is the
    # default until the scoring engine exists, so an image is never shown
    # as "authentic" by mistake (that would be a false all-clear).
    UNCHECKED = "unchecked"
    AUTHENTIC = "authentic"      # tools ran and found no signs of editing or hidden data
    SUSPICIOUS = "suspicious"    # some oddities, needs a closer look
    MANIPULATED = "manipulated"  # strong signs the image was edited
    MALICIOUS = "malicious"      # contains hidden code / dangerous payload


class FileInfo(BaseModel):
    """Basic facts about the uploaded file."""

    filename: str                # name given by the user (untrusted text!)
    size_bytes: int              # file size in bytes
    mime_type: str               # REAL type from magic bytes, e.g. "image/jpeg"
    format: str | None = None    # image format from Pillow, e.g. "JPEG", "PNG"
    width: int | None = None     # in pixels (None if it could not be read)
    height: int | None = None
    sha256: str                  # unique fingerprint of the file; also used
                                 # as the cache key so the same image is not
                                 # analysed (and API-billed) twice


class AnalysisResult(BaseModel):
    """Everything we found out about one image."""

    file: FileInfo

    # A JPEG copy of the picture, "data:image/jpeg;base64,...", ONLY for
    # types most browsers cannot show (HEIC, TIFF). None = the website shows
    # the uploaded file itself. Pixels only: no metadata in it.
    preview: str | None = None

    # All findings from all tools, in one list. Starts empty; each tool
    # adds its own. `default_factory=list` gives every result a NEW empty
    # list (a shared default list would leak data between results).
    findings: list[Finding] = Field(default_factory=list)

    # ---- Each tool's full result, for its own panel on the website ----
    # The findings above are the short version; these hold all the details.
    # `None` = that tool did not run.

    # Phase 2: file fingerprints (MD5, SHA-1, SHA-256) and the extension check.
    digest: DigestResult | None = None

    # Phase 2: EXIF metadata (camera, software, dates, GPS, all tags).
    metadata: MetadataResult | None = None

    # Phase 2: estimated JPEG quality and the raw compression tables.
    # (Present for every image; `is_jpeg` is False for PNG, WebP, ...)
    jpeg_quality: JpegQualityResult | None = None

    # Which app the photo passed through (WhatsApp, Facebook, Telegram ...).
    service: ServiceTracesResult | None = None

    # Phase 4: Content Credentials (C2PA), read and verified.
    c2pa: C2paResult | None = None

    # Phase 2: Error Level Analysis (ELA picture + hotspots with markers).
    ela: ElaResult | None = None

    # Phase 2: readable text inside the file (addresses, code, hidden data).
    strings: StringsResult | None = None

    # Phase 2: content hidden under fully transparent pixels (+ revealed image).
    hidden_pixels: HiddenPixelsResult | None = None
    stego: StegoResult | None = None             # data in the lowest bits
    # Steganography engine 1 (Pixel): a file or message READ out of the
    # lowest bits, zsteg-style (stego above only measures them).
    stego_pixel: StegoPixelResult | None = None
    # Steganography engine 2 (Statistical): SPA, the RS + SPA mix and a ±1
    # test, as a second opinion. Shown only: it never changes the score yet.
    stego_stats: StegoStatsResult | None = None
    # Steganography engine 3 (Structure): the PNG chunks / JPEG segments,
    # wrong checksums, bytes between blocks, files carved out (binwalk-style).
    stego_structure: StegoStructureResult | None = None
    # Steganography engine 4 (Frequency): JPEG only. JSteg chi-square on the
    # stored DCT numbers; the F5 estimate is shown, never scored.
    stego_frequency: StegoFrequencyResult | None = None
    # Steganography engine 5 (Payload): WHAT each hidden piece the other
    # engines found is (file type, code, text, encrypted, entropy).
    stego_payload: StegoPayloadResult | None = None
    # Steganography engine 6 (Metadata): encoded blocks, random text, text
    # after the zero byte and oversize values inside the metadata fields.
    stego_metadata: StegoMetadataResult | None = None

    # Phase 3: does the small preview stored in EXIF match the picture?
    thumbnail: ThumbnailResult | None = None

    # Phase 3: is the sensor grain even, or are there smooth islands?
    noise: NoiseResult | None = None

    # Phase 3: does a part of the photo appear twice (copied and pasted)?
    copy_move: CopyMoveResult | None = None

    # Phase 3: was some area saved at a different JPEG quality before?
    jpeg_ghost: JpegGhostResult | None = None

    # Phase 7: the forensic heatmap. ELA, noise, copy-move and JPEG ghost
    # laid on top of each other: one "suspicious areas" overlay (transparent
    # WebP) and the regions where tools agree. Makes no findings of its own;
    # its regions feed the score engine's same-region boost.
    heatmap: HeatmapResult | None = None

    # Phase 3: the histograms, and was brightness/contrast stretched afterwards?
    histogram: HistogramResult | None = None

    # Phase 3: picture of which way the light falls (a view only, no verdict).
    luminance_gradient: LuminanceGradientResult | None = None

    # Phase 3: colour components (a view only, no verdict).
    pca: PcaResult | None = None

    # Phase 5: GPS from EXIF (map position, clock check) and its address.
    gps: GpsResult | None = None
    # Phase 5 - text read from the photo (signs, boards); a clue to the place.
    ocr: OcrResult | None = None
    # Phase 5b - which phone the EXIF make/model is (AI knowledge, may be out
    # of date). A description only: it adds no findings and never scores.
    device: DeviceInfo | None = None

    # Phase 5c - device intelligence, FACTS ONLY (no AI, no guessing).
    # The iOS / iPadOS / Android version the photo's own metadata states
    # ("17.2.1"), or None when the photo does not say it.
    device_software: OsVersion | None = None
    # Does that phone model / software version still get security updates?
    # (endoflife.date; nothing about the photo is sent.)
    device_support: SupportInfo | None = None
    # Known security bugs in that software version, and which ones are used
    # in real attacks (NVD + CISA). Only the version text is sent.
    # Both describe the device: they add no findings and never score - an
    # old phone does not make a photo fake.
    device_cves: CveReport | None = None
    # Phase 5d - plain-words explanation of those bugs (Google Gemini), ONLY
    # for an old phone (updates ended, or bugs used in real attacks). Sends
    # the phone name, version and the public bug list, never the photo.
    # An AI description: no findings, never scores.
    device_vulns: VulnExplanation | None = None

    # Overall risk: 0 = nothing suspicious ... 100 = very dangerous.
    # `ge`/`le` make Pydantic reject numbers outside 0-100.
    risk_score: int = Field(default=0, ge=0, le=100)

    # Overall label that matches the score.
    # Starts as "unchecked"; the scoring engine sets the real verdict.
    verdict: Verdict = Verdict.UNCHECKED

    # One sentence explaining the verdict, for the results header.
    # `None` until the scoring engine has run.
    verdict_summary: str | None = None

    # The 1-3 finding titles that decided the verdict, strongest first.
    # Empty for "authentic" (nothing decided it: nothing was found).
    verdict_reasons: list[str] = Field(default_factory=list)

    # How the score was made (score engine): one Σ score per section
    # (File & metadata, Location, Provenance, Edit detection, Hidden data,
    # Steganography, Lookups), and how far to trust the result: coverage
    # (tools that ran), reliability (JPEG quality, re-saved by an app),
    # agreement between sections -> confidence high / medium / low.
    # The confidence never changes the verdict. None until scoring has run.
    score_breakdown: CombinedScore | None = None

    # When the analysis ran, in UTC. Used in the PDF report as the timestamp.
    analyzed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
