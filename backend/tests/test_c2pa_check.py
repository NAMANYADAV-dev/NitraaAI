"""
Tests for app/services/security/c2pa_check.py (Content Credentials).

The images are signed HERE, with a throw-away certificate made for each test
run (the official c2pa library signs, the same library reads). So the tests
need no sample files and no internet.

The most important test is `test_never_fetches_a_remote_record`: an image
that points to a record on a server must not make our server call it.
"""

import datetime as dt
import http.server
import io
import json
import threading

import c2pa
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from PIL import Image

from app.schemas.finding import Severity
from app.services import scoring
from app.services.security import c2pa_check
from app.services.security.c2pa_check import MAX_ACTIONS, MAX_TEXT, analyze_c2pa

AI = "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"
CAMERA = "http://cv.iptc.org/newscodes/digitalsourcetype/digitalCapture"


# ---------- signing helpers ----------

def _usage(sign: bool) -> x509.KeyUsage:
    return x509.KeyUsage(digital_signature=sign, content_commitment=False, key_encipherment=False,
                         data_encipherment=False, key_agreement=False, key_cert_sign=not sign,
                         crl_sign=not sign, encipher_only=False, decipher_only=False)


@pytest.fixture(scope="module")
def signer_pems():
    """A test root certificate and a signing certificate made by it."""
    now = dt.datetime.now(dt.UTC)
    root_key, leaf_key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    root_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test Root"),
                           x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Test Org")])
    leaf_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test Camera Co"),
                           x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Test Org")])

    def cert(subject, key, issuer_key, ca):
        builder = (x509.CertificateBuilder().subject_name(subject).issuer_name(root_name)
                   .public_key(key.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=30))
                   .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
                   .add_extension(_usage(sign=not ca), critical=True)
                   .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False))
        if not ca:
            builder = (builder.add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.EMAIL_PROTECTION]),
                                             critical=False)
                       .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()),
                                      critical=False))
        return builder.sign(issuer_key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM)

    chain = cert(leaf_name, leaf_key, root_key, ca=False) + cert(root_name, root_key, root_key, ca=True)
    key = leaf_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                 serialization.NoEncryption())
    return chain, key


def _picture(fmt: str = "JPEG", size=(160, 120)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (40, 120, 200)).save(buffer, fmt, **({"quality": 90} if fmt == "JPEG" else {}))
    return buffer.getvalue()


def sign(pems, actions, fmt="JPEG", title="test.jpg", generator="Test Generator", remote_url=None) -> bytes:
    """A picture signed with Content Credentials listing `actions`."""
    chain, key = pems
    signer = c2pa.Signer.from_info(c2pa.C2paSignerInfo(c2pa.C2paSigningAlg.ES256, chain, key, None))
    manifest = {"claim_generator_info": [{"name": generator, "version": "1.0"}], "title": title,
                "assertions": [{"label": "c2pa.actions", "data": {"actions": actions}}]}
    context = c2pa.Context.from_dict({"verify": {"verify_after_sign": False}})
    builder = c2pa.Builder(json.dumps(manifest), context=context)
    if remote_url:
        builder.set_no_embed()
        builder.set_remote_url(remote_url)
    out = io.BytesIO()
    mime = "image/jpeg" if fmt == "JPEG" else "image/png"
    builder.sign(signer, mime, io.BytesIO(_picture(fmt)), out)
    return out.getvalue()


def created(source=AI, software="Imaginary AI 3"):
    return {"action": "c2pa.created", "digitalSourceType": source, "softwareAgent": {"name": software}}


def tamper(data: bytes) -> bytes:
    """Change one byte of the picture (inside the JPEG scan data)."""
    changed = bytearray(data)
    changed[data.rfind(b"\xff\xda") + 200] ^= 0x55
    return bytes(changed)


def titles(result):
    return [(f.severity, f.title) for f in result.findings]


# ---------- no Content Credentials ----------

@pytest.mark.parametrize("fmt", ["JPEG", "PNG"])
def test_plain_image_has_none(fmt):
    result = analyze_c2pa(_picture(fmt), f"image/{fmt.lower()}")
    assert (result.present, result.status, result.findings) == (False, "none", [])


def test_format_the_library_does_not_read_is_not_tried():
    assert analyze_c2pa(b"BM" + b"\x00" * 100, "image/bmp").status == "none"


def test_missing_library_is_not_an_error(monkeypatch):
    def no_library(*_):
        raise ImportError("no c2pa")
    monkeypatch.setattr(c2pa_check, "_read", no_library)
    assert analyze_c2pa(b"anything", "image/jpeg").status == "none"


# ---------- valid records ----------

def test_ai_image_is_read_and_verified(signer_pems):
    result = analyze_c2pa(sign(signer_pems, [created()]), "image/jpeg")
    assert result.present and result.status == "valid"
    assert result.signer == "Test Camera Co" and result.signer_org == "Test Org"
    assert result.generator == "Test Generator 1.0"
    assert result.title == "test.jpg"
    assert result.source_type == "trainedAlgorithmicMedia" and result.ai
    assert result.source_words == "made by a generative AI model"
    assert [(a.action, a.software) for a in result.actions] == [("created", "Imaginary AI 3")]
    assert result.failures == [] and result.manifests == 1
    assert (Severity.HIGH, "Content Credentials say: made by a generative AI model") in titles(result)


def test_ai_label_already_in_xmp_is_not_counted_twice(signer_pems):
    result = analyze_c2pa(sign(signer_pems, [created()]), "image/jpeg", xmp_source="trainedAlgorithmicMedia")
    ai = [f for f in result.findings if f.title.startswith("Content Credentials say")]
    assert ai[0].severity == Severity.INFO
    assert "already counted" in ai[0].detail


def test_camera_photo_with_no_edits_is_info(signer_pems):
    result = analyze_c2pa(sign(signer_pems, [created(CAMERA, "Test Camera")]), "image/jpeg")
    assert result.status == "valid" and not result.ai
    assert result.source_words == "taken with a digital camera"
    assert {f.severity for f in result.findings} == {Severity.INFO}
    assert (Severity.INFO, "Content Credentials say: taken with a digital camera") in titles(result)
    ok = [f for f in result.findings if f.title.startswith("Content Credentials check out")]
    assert ok[0].title == "Content Credentials check out, signed by Test Camera Co (Test Org)"
    assert "not checked against the official C2PA trust list" in ok[0].detail


def test_declared_edits_are_low(signer_pems):
    actions = [created(CAMERA, "Test Camera"), {"action": "c2pa.cropped"}, {"action": "c2pa.color_adjustments"}]
    result = analyze_c2pa(sign(signer_pems, actions), "image/jpeg")
    assert [a.action for a in result.actions] == ["created", "cropped", "adjusted colours"]
    edits = [f for f in result.findings if f.title.startswith("Content Credentials list edits")]
    assert edits[0].severity == Severity.LOW
    assert edits[0].title == "Content Credentials list edits: cropped, adjusted colours"


def test_png_is_read_too(signer_pems):
    result = analyze_c2pa(sign(signer_pems, [created()], fmt="PNG", title="test.png"), "image/png")
    assert result.status == "valid" and result.ai


def test_unknown_action_name_is_made_readable(signer_pems):
    result = analyze_c2pa(sign(signer_pems, [created(CAMERA), {"action": "com.example.made_sharper"}]),
                          "image/jpeg")
    assert result.actions[1].action == "com.example.made sharper"


# ---------- records that do not check out ----------

def test_change_after_signing_is_high(signer_pems):
    result = analyze_c2pa(tamper(sign(signer_pems, [created(CAMERA)])), "image/jpeg")
    assert result.status == "invalid"
    assert "assertion.dataHash.mismatch" in result.failure_codes
    assert result.failures == ["the picture was changed after it was signed"]
    assert (Severity.HIGH, "Changed after its Content Credentials were signed") in titles(result)
    # A broken record is not also called "checks out".
    assert not any(f.title.startswith("Content Credentials check out") for f in result.findings)


def test_untrusted_certificate_alone_is_not_a_failure(signer_pems):
    # Our test certificate is on no trust list; that is expected (see the
    # module docstring), so it must not turn the record "invalid".
    result = analyze_c2pa(sign(signer_pems, [created(CAMERA)]), "image/jpeg")
    assert "signingCredential.untrusted" not in result.failure_codes
    assert result.status == "valid"


def test_broken_record_is_unreadable_low(signer_pems):
    broken = bytearray(sign(signer_pems, [created()]))
    claim = broken.find(b"c2cl") + 8              # inside the signed claim box
    broken[claim:claim + 8] = bytes(b ^ 0xA5 for b in broken[claim:claim + 8])
    result = analyze_c2pa(bytes(broken), "image/jpeg")
    assert result.present and result.status == "unreadable"
    assert titles(result) == [(Severity.LOW, "Content Credentials are damaged")]


# ---------- safety ----------

def test_settings_turn_off_every_fetch():
    assert c2pa_check.SETTINGS["verify"] == {"remote_manifest_fetch": False, "ocsp_fetch": False}
    assert c2pa_check.SETTINGS["core"]["allowed_network_hosts"] == []
    c2pa.Context.from_dict(c2pa_check.SETTINGS)      # the library accepts them


def test_never_fetches_a_remote_record(signer_pems):
    requests: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):                     # noqa: N802 (http.server's name)
            requests.append(self.path)
            self.send_response(404)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/record.c2pa"
        result = analyze_c2pa(sign(signer_pems, [created()], remote_url=url), "image/jpeg")
    finally:
        server.shutdown()
    assert requests == []
    assert result.status == "remote" and result.remote_host == "127.0.0.1"
    assert titles(result) == [(Severity.INFO, "Content Credentials are stored online")]
    assert "never follows links" in result.findings[0].detail


def test_long_untrusted_text_is_capped(signer_pems):
    actions = [created(software="S" * 5000)] + [{"action": "c2pa.edited"}] * 40
    result = analyze_c2pa(sign(signer_pems, actions, title="T" * 5000, generator="G" * 5000), "image/jpeg")
    assert len(result.title) == MAX_TEXT and len(result.actions[0].software) == MAX_TEXT
    assert len(result.generator) <= MAX_TEXT
    assert len(result.actions) == MAX_ACTIONS
    assert all(len(f.title) <= 120 for f in result.findings)


def test_odd_record_shapes_do_not_crash(monkeypatch):
    for store in ({}, {"manifests": []}, {"active_manifest": "x", "manifests": {"x": "text"}},
                  {"active_manifest": "x", "manifests": {"x": {"assertions": [1, {"label": "c2pa.actions",
                                                                                  "data": [1]}]}}},
                  {"active_manifest": "x", "manifests": {"x": {"signature_info": "text",
                                                               "claim_generator_info": [None]}},
                   "validation_results": []}):
        monkeypatch.setattr(c2pa_check, "_read", lambda *_, s=store: (s, "Valid"))
        analyze_c2pa(b"x", "image/jpeg")       # must not raise


# ---------- scoring and the whole analysis ----------

def test_c2pa_counts_as_an_editing_tool():
    assert "c2pa" in scoring.EDITING_TOOLS and "c2pa" not in scoring.HIDING_TOOLS


def test_whole_analysis(client, signer_pems):
    data = sign(signer_pems, [created()])
    response = client.post("/api/analyze", files={"file": ("ai.jpg", data, "image/jpeg")})
    assert response.status_code == 200
    body = response.json()
    assert body["c2pa"]["status"] == "valid" and body["c2pa"]["ai"] is True
    assert body["verdict"] == "manipulated"
    assert any(f["tool"] == "c2pa" for f in body["findings"])


def test_whole_analysis_plain_photo(client):
    response = client.post("/api/analyze", files={"file": ("plain.jpg", _picture(), "image/jpeg")})
    assert response.json()["c2pa"]["status"] == "none"
