"""
c2pa_check.py  -  Phase 4: Content Credentials (C2PA).

WHAT IT IS:
    C2PA ("Coalition for Content Provenance and Authenticity") is the
    standard behind "Content Credentials": a SIGNED record inside the file
    that says which camera or app made it, whether AI generated it, and
    what was done to it since. Adobe (Photoshop, Firefly), OpenAI, Google
    (Pixel camera), Samsung, Microsoft, Leica, Nikon and others write it.
    Because it is signed, changing the picture afterwards breaks it.

WHAT IT DOES:
    `analyze_c2pa(data, mime_type)` uses the official c2pa-python library to
    read AND verify the record, and returns a C2paResult:
        status  none        no Content Credentials (most images)
                valid       the signature and every hash check out
                invalid     something does not check out, e.g. the picture
                            was changed after signing
                remote      the record is stored online (not fetched, below)
                unreadable  there is C2PA data, but it is broken
        who signed it, the app that made it, when, the AI label, the list
        of recorded actions (created, edited, cropped ...), the parts it was
        made from ("ingredients"), and the failed checks in plain words.

WHAT "VALID" DOES AND DOES NOT MEAN:
    Valid = the record was signed by the certificate inside it and the
    picture has not changed since. We do NOT check that certificate against
    the official C2PA trust list (it would have to be downloaded and kept
    up to date), so WHO signed it is what the certificate claims, not
    confirmed. Anyone can sign with their own certificate. The website says
    so. ("signingCredential.untrusted" is therefore expected and not shown
    as a failure.)

SAFETY (an image is untrusted input):
    The library can fetch things from the internet: a "remote manifest"
    from a link inside the image, and certificate revocation (OCSP). Both
    are switched OFF and no host is allowed (SETTINGS below), so an image
    can never make our server call a URL. tests/test_c2pa_check.py proves it
    with a local server that must receive zero requests.
    All text from the record is untrusted: capped in length and count, and
    shown only as plain text.
"""

import io
import json
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from app.schemas.finding import Finding, Severity
from app.services.forensics.xmp import SOURCE_TYPES

TOOL = "c2pa"

# Never touch the network (see SAFETY). Checked to exist in the library.
SETTINGS = {
    "verify": {"remote_manifest_fetch": False, "ocsp_fetch": False},
    "core": {"allowed_network_hosts": []},
}

# Formats the library reads (others: status "none" without trying).
FORMATS = {
    "image/jpeg", "image/png", "image/webp", "image/tiff", "image/gif",
    "image/heic", "image/heif", "image/avif",
}

MAX_TEXT = 120
MAX_ACTIONS = 20
MAX_INGREDIENTS = 10

# Failure codes that are expected for us (no trust list, no OCSP): not shown.
IGNORED_CODES = {"signingCredential.untrusted", "signingCredential.ocsp.skipped", "timeStamp.untrusted"}

# Plain words for the C2PA action names (c2pa.org specification).
ACTIONS = {
    "c2pa.created": "created",
    "c2pa.opened": "opened an existing file",
    "c2pa.placed": "placed another image in it",
    "c2pa.edited": "edited",
    "c2pa.edited.metadata": "edited the metadata",
    "c2pa.color_adjustments": "adjusted colours",
    "c2pa.cropped": "cropped",
    "c2pa.resized": "resized",
    "c2pa.orientation": "rotated or flipped",
    "c2pa.filtered": "applied a filter",
    "c2pa.drawing": "drew on it",
    "c2pa.removed": "removed something",
    "c2pa.repackaged": "repackaged (no change to the picture)",
    "c2pa.transcoded": "converted to another format",
    "c2pa.converted": "converted to another format",
    "c2pa.published": "published",
    "c2pa.redacted": "redacted part of it",
    "c2pa.watermarked": "added a watermark",
}

# Plain words for the failure codes people are most likely to meet.
FAILURES = {
    "assertion.dataHash.mismatch": "the picture was changed after it was signed",
    "assertion.boxesHash.mismatch": "the picture was changed after it was signed",
    "assertion.bmffHash.mismatch": "the picture was changed after it was signed",
    "assertion.hashedURI.mismatch": "part of the record was changed after it was signed",
    "claimSignature.mismatch": "the signature does not match the record",
    "claimSignature.missing": "the record has no signature",
    "claimSignature.outsideValidity": "the certificate was not valid when it signed",
    "signingCredential.expired": "the signing certificate has expired",
    "signingCredential.revoked": "the signing certificate was revoked",
    "signingCredential.invalid": "the signing certificate is not valid",
    "assertion.missing": "a part of the record is missing",
    "ingredient.manifest.mismatch": "an image it was made from does not match its own record",
}
CHANGED_AFTER_SIGNING = {"assertion.dataHash.mismatch", "assertion.boxesHash.mismatch", "assertion.bmffHash.mismatch"}

# Digital source type -> plain words (the severities come from xmp.py's
# SOURCE_TYPES, so the same fact weighs the same from XMP or C2PA).
SOURCES = {
    "trainedAlgorithmicMedia": "made by a generative AI model",
    "compositeWithTrainedAlgorithmicMedia": "edited with AI: AI-made parts mixed in",
    "algorithmicallyEnhanced": "changed by an algorithm beyond normal corrections",
    "algorithmicMedia": "made purely by an algorithm, without a camera",
    "compositeSynthetic": "a mix that includes made-up parts",
    "digitalCapture": "taken with a digital camera",
    "computationalCapture": "taken with a camera that combines several shots (phone night mode, HDR)",
    "negativeFilm": "scanned from a film negative",
    "positiveFilm": "scanned from a slide",
    "print": "scanned from a print",
    "screenCapture": "a screenshot",
}


class C2paAction(BaseModel):
    action: str                # plain words, e.g. "cropped"
    code: str                  # e.g. "c2pa.cropped"
    software: str = ""         # the app that did it
    when: str = ""             # as written in the record


class C2paResult(BaseModel):
    """What the Content Credentials say, and whether they check out."""

    present: bool = False
    status: str = "none"                 # none / valid / invalid / remote / unreadable
    signer: str = ""                     # who the certificate says signed it (NOT trust-checked)
    signer_org: str = ""
    signed_at: str = ""                  # trusted timestamp, when there is one
    generator: str = ""                  # app that wrote the record, e.g. "Adobe Photoshop 26.0"
    title: str = ""
    source_type: str = ""                # IPTC digital source type code
    source_words: str = ""               # plain words for it
    ai: bool = False                     # made or edited with generative AI
    actions: list[C2paAction] = Field(default_factory=list)
    ingredients: list[str] = Field(default_factory=list)   # titles of images it was made from
    manifests: int = 0                   # records in the file (one per signed step)
    failures: list[str] = Field(default_factory=list)      # plain words
    failure_codes: list[str] = Field(default_factory=list)
    remote_host: str = ""                # where a remote record is kept (never fetched)
    findings: list[Finding] = Field(default_factory=list)


def _text(value: object) -> str:
    return " ".join(str(value).split())[:MAX_TEXT] if value not in (None, "") else ""


def _source_code(value: object) -> str:
    """'http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia' -> the last part."""
    return _text(value).rstrip("/").rsplit("/", 1)[-1] if value else ""


def _generator(manifest: dict) -> str:
    info = manifest.get("claim_generator_info")
    if isinstance(info, list) and info and isinstance(info[0], dict):
        name, version = _text(info[0].get("name")), _text(info[0].get("version"))
        return f"{name} {version}".strip()[:MAX_TEXT]
    return _text(manifest.get("claim_generator")).split("/")[0]


def _actions(manifest: dict) -> tuple[list[C2paAction], str]:
    """The recorded actions and the first digital source type found."""
    actions: list[C2paAction] = []
    source = ""
    for assertion in manifest.get("assertions") or []:
        if not isinstance(assertion, dict) or not str(assertion.get("label", "")).startswith("c2pa.actions"):
            continue
        data = assertion.get("data")
        for item in (data.get("actions") if isinstance(data, dict) else None) or []:
            if not isinstance(item, dict):
                continue
            code = _text(item.get("action"))
            agent = item.get("softwareAgent")
            software = _text(agent.get("name") if isinstance(agent, dict) else agent)
            source = source or _source_code(item.get("digitalSourceType"))
            if len(actions) < MAX_ACTIONS:
                actions.append(C2paAction(action=ACTIONS.get(code, code.removeprefix("c2pa.").replace("_", " ")),
                                          code=code, software=software, when=_text(item.get("when"))))
    return actions, source


def _read(data: bytes, mime_type: str):
    """(manifest store as a dict, validation state) or an exception."""
    import c2pa          # imported here: the analysis still runs if the library is missing

    context = c2pa.Context.from_dict(SETTINGS)
    with c2pa.Reader(mime_type, io.BytesIO(data), context=context) as reader:
        return json.loads(reader.json()), reader.get_validation_state()


def analyze_c2pa(data: bytes, mime_type: str, xmp_source: str | None = None) -> C2paResult:
    """Read and verify the Content Credentials, if the file has any.

    `xmp_source`: the digital source type the XMP label already gave (scored
    by the metadata tool). The same label here only confirms it, so it is
    INFO and one fact is not counted twice.
    """
    result = C2paResult()
    if mime_type not in FORMATS:
        return result
    try:
        store, state = _read(data, mime_type)
    except ImportError:
        return result
    except Exception as error:                       # the library's errors are all C2paError
        message = str(error)
        if "ManifestNotFound" in type(error).__name__ or "no JUMBF" in message or "ManifestNotFound" in message:
            return result                            # no Content Credentials: the usual case
        result.present = True
        if message.startswith("Remote:") or "remote manifest" in message.lower():
            result.status = "remote"
            url = message.split("from url", 1)[-1].strip() if "from url" in message else ""
            result.remote_host = _text(urlparse(url).hostname or "")
        else:
            result.status = "unreadable"
        result.findings = _findings(result)
        return result

    manifests = store.get("manifests") if isinstance(store, dict) else None
    manifests = manifests if isinstance(manifests, dict) else {}
    active = manifests.get(store.get("active_manifest")) if isinstance(store, dict) else None
    if not isinstance(active, dict):
        return result
    result.present = True
    result.manifests = len(manifests)
    result.generator = _generator(active)
    result.title = _text(active.get("title"))
    signature = active.get("signature_info") if isinstance(active.get("signature_info"), dict) else {}
    result.signer = _text(signature.get("common_name"))
    result.signer_org = _text(signature.get("issuer"))
    result.signed_at = _text(signature.get("time"))
    result.actions, result.source_type = _actions(active)
    result.source_words = SOURCES.get(result.source_type, "")
    result.ai = result.source_type in ("trainedAlgorithmicMedia", "compositeWithTrainedAlgorithmicMedia")
    for ingredient in (active.get("ingredients") or [])[:MAX_INGREDIENTS]:
        if isinstance(ingredient, dict):
            result.ingredients.append(_text(ingredient.get("title")) or "an image without a name")

    validation = store.get("validation_results") if isinstance(store, dict) else None
    failures = (validation or {}).get("activeManifest", {}).get("failure", []) if isinstance(validation, dict) else []
    codes = [_text(f.get("code")) for f in failures if isinstance(f, dict)]
    result.failure_codes = [c for c in dict.fromkeys(codes) if c and c not in IGNORED_CODES][:10]
    result.failures = list(dict.fromkeys(FAILURES.get(c, c) for c in result.failure_codes))
    result.status = "invalid" if state == "Invalid" or result.failure_codes else "valid"
    result.findings = _findings(result, xmp_source)
    return result


def _who(result: C2paResult) -> str:
    who = result.signer or "an unnamed signer"
    return who + (f" ({result.signer_org})" if result.signer_org and result.signer_org != result.signer else "")


def _findings(result: C2paResult, xmp_source: str | None = None) -> list[Finding]:
    findings: list[Finding] = []
    not_checked = ("The signer is what its certificate claims; it was not checked against the official C2PA "
                   "trust list, and anyone can sign with their own certificate.")

    if result.status == "remote":
        findings.append(Finding(
            tool=TOOL, severity=Severity.INFO, title="Content Credentials are stored online",
            detail=("The file points to Content Credentials kept on another server"
                    + (f" ({result.remote_host})" if result.remote_host else "")
                    + ". For safety our server never follows links found inside an image, so they were not "
                    "checked. You can check the file yourself at contentcredentials.org/verify."),
            evidence={"remote_host": result.remote_host},
        ))
        return findings
    if result.status == "unreadable":
        findings.append(Finding(
            tool=TOOL, severity=Severity.LOW, title="Content Credentials are damaged",
            detail=("The file contains Content Credentials data, but it is broken and cannot be read. Editing "
                    "software that does not understand them can damage them, and so can a deliberate edit."),
        ))
        return findings

    evidence = {"signer": result.signer, "generator": result.generator, "source_type": result.source_type,
                "failures": result.failure_codes}
    if result.status == "invalid":
        changed = any(code in CHANGED_AFTER_SIGNING for code in result.failure_codes)
        findings.append(Finding(
            tool=TOOL, severity=Severity.HIGH if changed else Severity.MEDIUM,
            title="Changed after its Content Credentials were signed" if changed
            else "Content Credentials do not check out",
            detail=(f"The file carries Content Credentials signed by {_who(result)}, but they fail: "
                    + "; ".join(result.failures) + ". "
                    + ("The signed record no longer matches the picture, so it was edited afterwards by "
                       "something that did not sign it." if changed else
                       "The record cannot be relied on.")),
            evidence=evidence,
        ))

    if result.source_type in SOURCE_TYPES and result.source_type in SOURCES:
        repeat = result.source_type == xmp_source
        severity = Severity.INFO if repeat else SOURCE_TYPES[result.source_type][0]
        findings.append(Finding(
            tool=TOOL, severity=severity,
            title=("Content Credentials say: " + result.source_words)[:120],
            detail=(f"The signed record says the picture was {result.source_words}"
                    + (f", by {result.actions[0].software}" if result.actions and result.actions[0].software else "")
                    + f" (digital source type \"{result.source_type}\"). "
                    + ("" if result.status == "invalid" else "The record checks out. ")
                    + ("It repeats the XMP label in the Metadata tab, which is already counted. " if repeat else "")
                    + not_checked),
            evidence=evidence,
        ))

    if result.status == "valid":
        edits = [a for a in result.actions if a.code not in ("c2pa.created", "c2pa.opened", "c2pa.repackaged",
                                                              "c2pa.transcoded", "c2pa.converted", "c2pa.published")]
        made_by = f" made with {result.generator}" if result.generator else ""
        if edits:
            words = ", ".join(dict.fromkeys(a.action for a in edits))
            findings.append(Finding(
                tool=TOOL, severity=Severity.LOW,
                title=f"Content Credentials list edits: {words}"[:120],
                detail=(f"The signed record{made_by} openly lists these edits: {words}. Declared edits are not "
                        "hidden tampering, but the picture is not straight from the camera. " + not_checked),
                evidence=evidence,
            ))
        else:
            findings.append(Finding(
                tool=TOOL, severity=Severity.INFO,
                title=f"Content Credentials check out, signed by {_who(result)}"[:120],
                detail=(f"The file carries a signed record{made_by}, and the picture has not changed since it was "
                        "signed. " + not_checked),
                evidence=evidence,
            ))
    return findings
