"""
digest.py  -  Phase 2 tool: the file's fingerprints ("digest").

WHAT IT DOES:
    `analyze_digest(data, filename, mime_type)` returns a DigestResult with:
        - MD5, SHA-1 and SHA-256 hashes of the exact file bytes
        - the file size
        - whether the file NAME's extension matches the file's REAL type
    and Findings for anything worth flagging.

WHAT A HASH IS:
    A hash is a short fingerprint calculated from every byte of the file.
    Change even one pixel or one metadata byte and the hash changes
    completely. So:
        - Investigators write hashes into their evidence record to prove the
          file they examined is the same file later ("chain of custody").
        - The same hash can be searched in databases such as VirusTotal
          (Phase 4) to see if a file is already known, e.g. as malware.
    Why three? MD5 and SHA-1 are old and can be forged on purpose, but many
    tools and databases still use them, so we show them for lookups.
    SHA-256 is the one to trust.

    It also adds three PERCEPTUAL fingerprints (perceptual_hash.py) made
    from what the picture looks like: they stay almost the same for a
    resized or re-saved copy, where every byte hash changes.

THE EXTENSION CHECK:
    The security gate already found the REAL type from the file's first
    bytes. Here we compare it with the extension in the name the user gave.
    "holiday.png" that is really a JPEG is harmless on its own, but
    disguising a file's type is also a classic trick to slip files past
    filters, so it is worth a finding.
"""

import hashlib

from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity
from app.services.forensics.perceptual_hash import PerceptualHashes, perceptual_hashes

TOOL = "digest"

# Which extensions are normal for each real file type.
EXPECTED_EXTENSIONS: dict[str, set[str]] = {
    "image/jpeg": {"jpg", "jpeg", "jpe", "jfif"},
    "image/png": {"png"},
    "image/webp": {"webp"},
    "image/gif": {"gif"},
    "image/tiff": {"tif", "tiff"},
    "image/bmp": {"bmp", "dib"},
    "image/heic": {"heic", "heif", "hif"},
    "image/heif": {"heif", "heic", "hif"},
}


class DigestResult(BaseModel):
    """The file's fingerprints and the extension check."""

    md5: str
    sha1: str
    sha256: str
    size_bytes: int
    # The extension from the uploaded name, e.g. "jpg" (None if there was none).
    extension: str | None = None
    # True when the extension fits the real type (None = no extension to check).
    extension_matches: bool | None = None
    # "Looks the same" fingerprints of the picture (pHash, dHash, aHash):
    # stay almost equal for resized or re-saved copies. None = unreadable.
    perceptual: PerceptualHashes | None = None
    findings: list[Finding] = Field(default_factory=list)


def _extension(filename: str) -> str | None:
    """'Holiday.Photo.JPG' -> 'jpg'. Returns None when there is no extension."""
    if "." not in filename:
        return None
    ext = filename.rsplit(".", 1)[1].strip().lower()
    return ext or None


def analyze_digest(data: bytes, filename: str, mime_type: str) -> DigestResult:
    """Calculate the hashes and check the extension.
    `filename` (already cleaned) and `mime_type` (the REAL type) both come
    from the security gate's FileInfo. They are passed as plain values, not
    the whole FileInfo, so this file does not import schemas/analysis.py,
    which will import THIS file (two files importing each other breaks Python)."""

    ext = _extension(filename)
    expected = EXPECTED_EXTENSIONS.get(mime_type, set())
    matches = (ext in expected) if ext else None

    result = DigestResult(
        md5=hashlib.md5(data).hexdigest(),
        sha1=hashlib.sha1(data).hexdigest(),
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        extension=ext,
        extension_matches=matches,
        perceptual=perceptual_hashes(data),
    )

    if matches is False:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.MEDIUM,
            title=f"Name says .{ext}, but the file is really {mime_type}",
            detail=(
                "The file's extension does not match what is actually inside it. This happens "
                "when a file is renamed by hand, and it is also a common trick to disguise a "
                "file's real type to get it past filters."
            ),
            evidence={"extension": ext, "real_type": mime_type},
        ))
    elif ext is None:
        result.findings.append(Finding(
            tool=TOOL,
            severity=Severity.INFO,
            title="File name has no extension",
            detail=f"The real type, read from the file's own bytes, is {mime_type}.",
            evidence={"real_type": mime_type},
        ))

    return result
