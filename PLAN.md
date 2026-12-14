# NetraAI — Project Plan

An image forensics and cybersecurity intelligence web app. It does everything FotoForensics does, plus more:
AI-image detection, steganography checks, hidden-payload detection, copy-move detection and exportable case reports.

---

## 1. What FotoForensics gives you (the baseline we must match)

| Tool | What it shows |
|---|---|
| Error Level Analysis (ELA) | Re-saves the JPEG at a known quality and shows the difference. Edited areas often stand out. |
| Metadata | EXIF, XMP, IPTC, MakerNotes: camera, software, dates, GPS. |
| JPEG % estimate | Guesses the quality the image was last saved at, from its quantization tables. |
| Hidden pixels | Shows colour data hidden under fully transparent (alpha) pixels. |
| ICC+ | Colour-profile info, which often reveals the editing software. |
| Digest | File hashes (MD5, SHA-1, SHA-256), size, dimensions. |
| Strings | Readable text found inside the raw file bytes. |

## 2. What we add on top (why ours is better)

### Image forensics
- **Noise analysis**: edited or pasted areas often have different noise.
- **Copy-move (clone) detection**: finds regions copied inside the same image.
- **Luminance gradient and PCA views**: show lighting and colour inconsistencies.
- **JPEG ghosts and double-compression check**: shows whether the image was saved as JPEG more than once.
- **Thumbnail mismatch**: compares the embedded EXIF thumbnail with the real image. If they differ, the image was edited after it was taken.
- **Histogram and channel views**: R/G/B/luminance histograms, single-channel views and a magnifier.

### AI and authenticity
- **AI-generated image detection**: an ML model run in the browser (ONNX).
- **C2PA / Content Credentials**: reads signed provenance data (used by Adobe, OpenAI, Google and camera makers).
- **AI-tool metadata signatures**: detects traces left by Midjourney, DALL·E, Stable Diffusion, Firefly and similar tools.

### Cybersecurity intelligence (our main difference)
- **File-type truth check**: compares magic bytes with the file extension (e.g. a `.jpg` that is really a ZIP or EXE).
- **Trailing-data and polyglot detection**: finds data hidden after the JPEG end marker (`FFD9`) or PNG `IEND` chunk, such as ZIP or RAR archives.
- **Steganography detection**: LSB bit-plane views, chi-square attack and RS analysis.
- **Embedded script/payload scan**: looks for PHP, JS, shell code or base64 blobs inside metadata or comments (classic web-shell-in-image attacks).
- **Hash reputation lookup**: checks the SHA-256 against VirusTotal (optional, user's own API key).
- **Perceptual hash (pHash)**: finds near-duplicate images and helps with OSINT.

### Location intelligence / OSINT ("where was this photo taken?")
Example: upload a photo of the Golden Temple. The app should say **"Golden Temple (Harmandir Sahib), Amritsar, Punjab, India"**, show it on a map, show 2–3 related photos of the place and a short description.

How it works, in order (**updated 2026-12-09: local OCR + Gemini instead of Google Cloud Vision**):
1. **GPS from EXIF** (if present): show it on a map, then turn the coordinates into an address with OpenStreetMap Nominatim (free). Warn the user that their photo leaks location. **Done** (`location/exif_gps.py`, `location/nominatim.py`, Location tab).
2. **Local OCR** (runs on our own server, nothing leaves it): **Tesseract** reads text in the image (shop signs, road signs, number plates, boards) in English, Hindi and Punjabi. It gives the text (searchable, copyable, its own tab), the scripts found (Latin / Devanagari / Gurmukhi ...) and place-name clues. Always on, needs no key.
3. **Place detection with Gemini** (Google's AI, free API key): only when the user presses **"Ask AI where this is"**, the backend sends Gemini a smaller copy of the image with **all metadata removed**, plus the OCR text marked as untrusted data. Gemini answers in a fixed JSON shape: place name, city, country, an estimated latitude/longitude, confidence (low / medium / high) and the visible clues it used (architecture, signs, script, vegetation). The answer is always shown as an **AI guess**, never as fact, and never changes the risk score on its own. **Done 2026-12-10** (`location/gemini.py`, model `gemini-3.5-flash-lite`; `POST /api/place-guess` with its own limits 5/minute per visitor and 200/day per site; two-click consent in the Location tab; the guess is a dashed teal "AI" ring on the map). Checked with one real call: Gemini trusts sign text too easily (a drawing with a "Golden Temple Road" sign got "high"), so the cross-check must not rely on "high" alone.
   - **Next (user's decision 2026-12-10):** an automatic phone lookup (launch date and latest software version, via Gemini with Google Search, only the model name sent, cached per model), and 2-3 photos of the guessed place from **Wikimedia Commons** ("No photos found" otherwise).
4. **Place info**: search the place name on **Wikipedia / Wikidata** (free) for a short description, and on **Wikimedia Commons** for 2–3 related photos.
5. **Cross-check (the cybersecurity part)**: compare the EXIF GPS position with Gemini's place. If the EXIF says Delhi but the photo shows the Golden Temple in Amritsar (hundreds of km apart, Gemini confidence high), flag **"Location metadata does not match image content — possible tampering or spoofed GPS"**. Distance thresholds depend on Gemini's confidence; a low-confidence guess never raises a finding.

Result card: place name, confidence, map pin, OCR clues, 2–3 related images, Wikipedia summary, and a match/mismatch verdict.

**Gemini honest limits and privacy:**
- **Free tier = limited requests** per minute and per day. When the limit is hit the app says "AI is busy, try again later"; nothing else breaks.
- **On the free tier, Google's terms allow it to use what is sent to improve its products, and people may review it.** So Gemini is **never automatic**: the image goes to Google only after the user presses the button and sees this notice. A paid key (or the user's own key, see Bring-your-own-key) removes that use.
- Gemini can be **wrong or invent places**, especially for ordinary streets. The confidence and clues are shown so the user can judge.
- **Prompt injection**: text in the image (OCR) and metadata are untrusted. They are sent marked as data, Gemini is told to ignore instructions inside them, and its answer must match the JSON shape or it is thrown away.
- The model name is a setting (`GEMINI_MODEL`), because Google renames models; check the current free model in Google's docs when the client is written.

### Device intelligence ("which phone took this, and is it old or vulnerable?")
Example: the photo's metadata says OPPO, model "CPH2xxx". The app should say: **OPPO Reno X, launched March 2022, runs Android 12 / ColorOS 12, support ended in 2024, 14 known security issues in its software line**, and show a verdict like "Outdated, no longer receives security updates".

We do **not** build a vulnerability scanner. We only search public sources and report what they say:
1. **Read the device** from EXIF: Make, Model, Software/firmware string, lens info. Phones often store a model code (e.g. `CPH2xxx`) that we map to a marketing name.
2. **Launch date and specs**: look up the model on Wikidata/Wikipedia (free), with a web-search API (Brave Search / SerpAPI / Tavily) as backup for GSMArena-style pages.
3. **Software version and support status**: if the metadata has an Android/iOS/ColorOS version or build string, check it against **endoflife.date** (free API) to see if that version is still supported.
4. **Known vulnerabilities**, from official public sources only:
   - **Android Security Bulletins** (source.android.com)
   - **OPPO / vendor security bulletins** (e.g. security.oppo.com)
   - **NVD CVE API** (NIST, free): CVEs for the Android/iOS version
   - **CISA KEV list** (free): flags CVEs that are known to be actively exploited
5. **Show the result** as a device card: name, launch date, age in years, software version, support status (Supported / Ending / End of life), CVE count, the most severe CVEs with links to the source, and a plain-language verdict.
6. **Cross-check (the cybersecurity part)**:
   - Photo date earlier than the phone's launch date → flag **"Photo claims to be taken before this phone existed — possible fake metadata"**.
   - Software field shows Photoshop/GIMP/Snapseed instead of the camera firmware → flag as edited.
   - Camera make and model don't match the image's resolution, lens or quantization tables normally used by that phone → flag as suspicious.

**Honest limits:**
- Many phones do **not** save the Android version or security patch level in the photo. Often we only get Make + Model, so the result is about the *phone model's* general history ("this model was on Android 12 and stopped getting updates in 2024"), not the exact patch level that phone had on the day of the photo. The app must say this clearly.
- Sources are public pages and databases, so some models (especially obscure or regional ones) won't be found. Show "not found" instead of guessing.
- A CVE list means "this software version had these known issues", not "this specific phone was hacked".

### Bring-your-own-key settings (optional AI enhancement)
A **Settings** panel where each user can paste their own API keys to unlock deeper results. The site works fully without any key; keys only add extras.

| Key | Unlocks |
|---|---|
| **OpenAI** (also Anthropic / Gemini as other choices) | Plain-language summary of all findings, vision-based place guess, explanation of suspicious metadata, written case-report narrative |
| Gemini | Place detection with the user's own key (otherwise the site's own free-tier key and its limits are used); a paid key also stops Google using the images to improve its products |
| VirusTotal | Hash reputation lookup |

How it is handled safely:
- The key is saved **only in the user's own browser** (sessionStorage by default; "Remember on this device" is an opt-in checkbox). It is **not** written to the server's `.env` file, because `.env` is shared by all users. The site's own `.env` only holds the site owner's keys.
- The key is sent to FastAPI per request in a header over HTTPS, used for that one call, and **never logged, stored or cached**. Logging middleware must strip the header.
- A "Test key" button checks the key and shows a clear error if it is wrong. The UI shows an estimated cost warning, since the user pays for their own usage.
- Consent notice: using AI sends the image and extracted data to the provider the user chose.
- **Prompt-injection protection:** text found inside the image (OCR) or in metadata is untrusted. It is passed to the AI clearly marked as data, and the AI never decides the risk score. All verdicts come from the forensic checks; the AI only explains them, and its output is labelled "AI-generated explanation".

### One-click reverse image search
Buttons for **Google Lens, Yandex, TinEye and Bing**. These sites need the image at a public URL, so the app uploads it to temporary storage with a link that expires after ~10 minutes, then opens each site with that link. The user must tick a consent box first, because the image leaves their device.

### OCR
Reads text inside the image with **Tesseract on our own server** (local, free, no key, nothing sent anywhere). Supports English, Hindi, Punjabi and other languages. Results are searchable and copyable, and feed into place detection as clues.

### Reporting
- **Risk score dashboard**: one combined verdict from all checks (Authentic / Suspicious / Manipulated / Malicious payload).
- **PDF case report** with hashes, timestamps and findings, for investigation use.
- **Case history**: saved analyses (optional login).

### Core intelligence upgrade (added 2026-12-14)
Five new features, built in this order:

| # | Feature | Type | What it does | Notes |
|---|---|---|---|---|
| 1 | **Forensic heatmap** | Measurement | Merges ELA, noise, copy-move, JPEG ghost and PCA maps into one "suspicious areas" overlay with an opacity slider. | Biggest upgrade for least work: all the inputs already exist. Normalise each map, then combine with weights. |
| 2 | **Advanced image quality assessment** | Measurement | Blur and sharpness (Laplacian variance), noise level, compression level, no-reference scores (BRISQUE / NIQE), also per region. | A pasted region often has different sharpness or blur from the rest. |
| 3 | **SAM 2 segmentation** | Helper | The user clicks an object; SAM 2 cuts it out; ELA, noise and quality checks run on that region and are compared with the background. | On click only (a few seconds on CPU). Use the smallest SAM 2 model. |
| 4 | **Object detection** | AI estimate | Labels objects (person, car, sign board ...) with boxes and confidence. Feeds OCR, location clues and SAM 2. | ⚠️ Ultralytics YOLO is **AGPL-3.0**. Either accept AGPL for the project or use an Apache-2.0 model such as **RT-DETR**. Decide before building. |
| 5 | **CLIP image understanding** | AI estimate | Image tags and "find similar images" search next to pHash. | Never used for "is this fake?". Search and tags only. |

**Rules for AI-estimate (guess-based) features** (user's decision 2026-12-14; replaces the 2026-12-13 "no guess features" rule):
1. **Test before shipping.** Keep our own test set (real photos plus AI-made and edited images). A model ships only if it scores well on it, and the site shows the tested accuracy ("tested on X images, Y% correct").
2. **Ensemble where possible.** When 2-3 models disagree, show "Unsure" instead of forcing a verdict.
3. **Allowed to abstain.** Show a result only when calibrated confidence is high; otherwise say "Not sure".
4. **Never in the risk score.** AI estimates have their own section, labelled **"AI estimate, not proof"**. Only measurements change the verdict (same rule as the Gemini place guess).
5. **Back it with evidence.** Pair each guess with real checks where they exist (AI-image guess + C2PA + AI-tool metadata signatures; object labels + OCR).
6. **Show why.** Give a heatmap or the clues the model used so the user can judge.

**Libraries (user's decision 2026-12-14):** both. Measurements (heatmap, quality, CFA, PRNU, timeline, sun check) stay **NumPy only**. AI-estimate features use **ONNX Runtime + downloaded models**, kept as an optional install so the NumPy-only checks still work without them.

**Hosting impact:** the backend runs on the free Hugging Face Spaces CPU tier. Heavy models (SAM 2, CLIP) run only on the user's click, load lazily, are exported to ONNX and run with ONNX Runtime, and have a timeout. Expect the Docker image to grow by about 1-2 GB.

**Skills needed:** PyTorch → ONNX export and ONNX Runtime on CPU; loading models from Hugging Face; NumPy (masks, map normalising and merging, quality metrics); lazy model loading, caching and timeouts in FastAPI; keeping the Docker image small; frontend canvas overlays (boxes, masks, heatmap with opacity slider) and click-to-select a point for SAM 2.

### Advanced forensics upgrade (Phase 8, added 2026-12-14)
Five more checks, built in this order. All of them feed the Phase 7 forensic heatmap.

| # | Feature | Type | What it does | Notes |
|---|---|---|---|---|
| 1 | **CFA / demosaicing analysis** | Measurement | A real camera sensor leaves a fixed colour-filter (Bayer) interpolation pattern. Finds regions where that pattern is missing: pasted areas and most AI-made images. | Easiest of the five. Works best on original or high-quality files; after heavy compression or resizing it says "not enough data". |
| 2 | **Image splicing detection** | Measurement + AI estimate | Combines existing checks (ELA, noise, JPEG ghosts, CFA) with an ML localisation model (e.g. TruFor, CAT-Net) to mark regions pasted from another image. | ⚠️ Many splicing models are research or non-commercial licences only: check the licence before using one. The ML map follows the AI-estimate rules. |
| 3 | **PRNU analysis (camera match)** | Measurement | PRNU is a camera sensor's fingerprint. The user uploads about 20+ reference photos from the claimed camera; we build its fingerprint and check whether the photo matches (PCE score). Without references, only a weak in-image consistency check is possible. | Strongest proof of "this camera took this photo". WhatsApp and Instagram compression and resizing destroy PRNU, so say so. Reference photos are not stored. |
| 4 | **AI-generated image detection** | AI estimate | Estimates whether the whole image was made by an AI generator. | Comes back under the AI-estimate rules (test set, more than one model, "Unsure", never in the risk score). Paired with C2PA, AI-tool metadata signatures and the CFA check. Detectors get weaker on new generators, so retest regularly. |
| 5 | **AI inpainting detection** | AI estimate | Finds areas that were erased and filled in by AI (object removal, generative fill) and shows them on the heatmap. | Hardest; the ML part is still research-grade. Inpainted regions lose noise, CFA and PRNU traces, so the measurements back it up. |

**Real-world limit:** most uploads come from WhatsApp, Instagram or screenshots: recompressed and resized. PRNU, CFA and inpainting traces get weak. Each check must detect this and say **"image too compressed for this check"** instead of giving a wrong result.

**Test datasets:** public splicing and inpainting sets (CASIA, Columbia, Coverage, DEFACTO) plus our own real and AI-made photos, used to measure accuracy before each AI-estimate check ships.

**Skills needed:** signal processing (wavelet denoising, Wiener filters, noise residuals, correlation and PCE); statistics (CFA periodicity tests, thresholds, false-positive rates); ML integration (ONNX models, licence checks); dataset building and evaluation; frontend reference-photo upload for PRNU and region overlays on the heatmap.

### Investigation and reporting upgrade (Phase 9, added 2026-12-14)
Six features, built in this order. The first three need no ML and no new heavy libraries. Three of them upgrade something that already exists.

| # | Feature | Already have | Type | What it adds |
|---|---|---|---|---|
| 1 | **Evidence timeline** | XMP edit history in the Metadata tab | Measurement | One timeline of every date: EXIF taken / digitised / modified, GPS time, XMP edits, C2PA, file date, phone launch date, software release date, "first seen online" (from reverse search, later). Flags impossible orders such as "modified before taken". |
| 2 | **Explainable forensic reports** | PDF + JSON export | Measurement | Each finding says **what we checked, what we found, why it matters, how sure we are, and what could cause a false alarm**. Heatmap crops in the PDF, a methods appendix with tool versions. An optional AI plain-language summary is labelled "AI-generated" and never changes the verdict. |
| 3 | **Chain of custody** | SHA-256 in the Digest tab | Measurement | A custody record: file hash at upload, server time (UTC), tool versions, every step taken. The report is signed (Ed25519) so any change is detectable, plus a free trusted timestamp (RFC 3161, e.g. freetsa.org). **No images are stored, only hashes.** Full multi-user custody needs the Phase 6 login and database. |
| 4 | **Scene classification + sun check** | No | AI estimate + measurement | Indoor/outdoor, day/night, scene type (Places365-style model, licence to check). Cross-checked with metadata: EXIF says 11 PM but the scene is bright daylight → flag. **Sun position check:** from GPS + time, calculate where the sun should be (pure math) and compare with the scene. |
| 5 | **Landmark second opinion** | Gemini "Ask AI where this is" button | AI estimate | A local model (can reuse Phase 7 CLIP) gives a second place guess without sending anything to Google. Agreement raises confidence; disagreement shows "Unsure". |
| 6 | **Reverse image search results in-app** | Clean copy + 4 buttons (Lens, Bing, Yandex, TinEye) | Facts (URLs) | Showing results inside NetraAI needs a paid API (SerpAPI, TinEye), so it is bring-your-own-key only, with consent, because the photo has to be put online briefly. Adds the "first seen online" date to the timeline. |

**Skills needed:** date parsing across all metadata formats; digital signatures (Ed25519 with Python `cryptography`); RFC 3161 timestamp requests; sun-position math (solar azimuth and elevation); scene and landmark models in ONNX (same NumPy-only open question as Phases 7-8); frontend timeline component, PDF layout with images, custody log view; clear "why it matters / what could be wrong" text for every finding type.

---

## 3. Tech stack

| Layer | Choice | Why |
|---|---|---|
| Framework | **Next.js 15 (App Router) + TypeScript** | As decided. |
| UI | **Tailwind CSS + shadcn/ui**, lucide-react icons | Fast, clean, dark "cyber" theme. |
| Upload | react-dropzone | Drag-and-drop, paste, URL. |
| State | Zustand | Simple global state for the current image and results. |
| Charts | Recharts | Histograms and score charts. |
| Map | Leaflet + react-leaflet (OpenStreetMap) | GPS location, free, no API key. |
| Heavy pixel work | **Web Workers + Canvas / OffscreenCanvas** | Runs in the user's browser: private, fast, free to host. |
| **Backend** | **Python 3.12 + FastAPI + Uvicorn** | Async, fast, auto-generated API docs (`/docs`), and Python has the best forensics libraries. |
| Server image processing | **Pillow + OpenCV + NumPy + SciPy** | Exact JPEG re-encoding for ELA, noise maps, copy-move (SIFT/ORB), PCA, FFT, JPEG ghosts. |
| Metadata | **PyExifTool** (full exiftool dump) + **exifread** | exiftool reads every tag that exists. `exifr` stays in the browser for instant preview. |
| File type | **python-magic** | Magic-byte detection. |
| Steganography | NumPy bit-plane analysis, chi-square / RS in Python (+ optional `stegano`, `zsteg` wrapper) | |
| C2PA | **c2pa-python** | Content Credentials. |
| AI detection | **PyTorch / ONNX Runtime + an open AI-image detector model** (Hugging Face) | Runs on the backend; can be swapped or upgraded without touching the frontend. |
| Backend validation | **Pydantic v2** | Request/response models; shared schema with the frontend via the OpenAPI spec. |
| Backend HTTP client | **httpx (async)** | Calls Gemini, Nominatim, NVD, Wikipedia and other outside APIs. |
| Background jobs | FastAPI BackgroundTasks first; **Celery/RQ + Redis** later | Slow checks (AI detection, reverse search) run without blocking the request. |
| Rate limiting | slowapi | Per-IP limits on all routes. |
| Backend tests | pytest + httpx test client | |
| OCR | **Tesseract** (local, on the backend, started directly with `subprocess`, no pytesseract) | Text in images (eng, hin, pan, ...). Free, private. The image goes in through a pipe as a clean grey PNG (never the uploaded file, never written to disk). Needs the Tesseract program installed (Docker image: apt with the hin and pan packs; Windows: the UB Mannheim installer). |
| Landmark / place detection | **Gemini API** (free key from Google AI Studio), on the user's click only | Reads the image and OCR clues, returns a place guess as JSON. Free tier has rate limits and Google may use free-tier content to improve its products. |
| Place info and related photos | Wikipedia REST API, Wikidata, Wikimedia Commons API | Free, no key. |
| Reverse geocoding | OpenStreetMap Nominatim | GPS → address, free (1 request/second limit). |
| Reverse-search temp hosting | Cloudflare R2 / S3 with expiring signed URLs | Needed for Google Lens / Yandex / TinEye links. |
| Device launch date and specs | Wikidata + Wikipedia, backup web-search API (Brave Search / SerpAPI / Tavily) | Model code → name, launch date. |
| Version support status | endoflife.date API | Free, no key. |
| Vulnerability lookup | NVD CVE API (NIST), CISA KEV list, Android Security Bulletins, vendor bulletins | Public sources only; cache results (NVD has rate limits). |
| AI place guess | Gemini (above) | The same call gives the place and the clues; no separate fallback needed. |
| Hashing | Web Crypto API (SHA) in the browser for instant digest; **hashlib + imagehash (pHash)** in the backend | |
| PDF report | **WeasyPrint or ReportLab** (backend) | Case report generated server-side from the Finding list. |
| Frontend validation | zod | Validates forms and API responses in the UI. |
| Database (phase 6) | PostgreSQL + **SQLAlchemy 2 + Alembic** (or Supabase) | Case history. |
| Auth (phase 6) | JWT/OAuth2 in FastAPI (`fastapi-users` or Auth.js on the frontend) | |
| Storage (phase 6) | Cloudflare R2 / S3 via `boto3` | Only when the user chooses to save. |
| Dependency management | **uv** (or Poetry) + `pyproject.toml` | |
| Deployment | Frontend: **Vercel (free Hobby)**. Backend: **Docker container on Hugging Face Spaces (free)**, or Render / Fly.io / Railway | The backend cannot run on Vercel: exiftool, OpenCV and the AI model are too big for serverless functions. See section 7. |

**Architecture:** two services.
- **Next.js (TypeScript)** is the user interface: upload, image viewer, result tabs, map, risk dashboard. It also does quick, private in-browser work (preview, SHA hashes).
- **FastAPI (Python)** does all the real analysis: ELA, noise, copy-move, metadata, security checks, AI detection, OCR (Tesseract), Gemini / Nominatim / Wikipedia / NVD lookups, risk score and PDF report. All third-party API keys live here only.
- They talk over a REST API. The frontend gets TypeScript types generated from FastAPI's OpenAPI spec (`openapi-typescript`), so both sides always agree on the data shapes.
- **The browser uploads images directly to FastAPI** (not through a Next.js proxy), because Vercel functions reject request bodies over ~4.5 MB. FastAPI's CORS is locked to the Vercel site's domain. The backend URL is public, so it is protected by rate limiting, size limits and (later) API tokens.

```
Browser ──loads UI──> Next.js on Vercel (free)
   │
   └──uploads image directly──> FastAPI in Docker (Hugging Face Spaces / Render / Fly.io)
                                   ├──> Pillow / OpenCV / exiftool / ONNX
                                   └──> Gemini, Nominatim, Wikipedia, NVD, CISA KEV, endoflife.date
```

---

## 4. Folder structure

```
Image_Data_Detection/
  frontend/                       # Next.js + TypeScript
    src/
      app/
        page.tsx                  # Landing + upload
        analyze/page.tsx          # Results workspace (tabs per tool)
      components/
        upload/                   # Dropzone, URL input
        viewer/                   # Zoom/pan image viewer, before/after slider
        tools/                    # One panel per analysis (ElaPanel, MetadataPanel, ...)
        report/                   # Risk score, verdict cards
      lib/
        api-client.ts             # Typed client (generated from OpenAPI)
        hashing.ts                # Quick in-browser SHA digest
      workers/                    # OCR, previews
      store/                      # Zustand store
      types/                      # Generated API types
  backend/                        # Python + FastAPI
    pyproject.toml
    app/
      main.py                     # FastAPI app, CORS, rate limit, security headers
      config.py                   # Settings from env vars (API keys)
      api/
        routes/
          analyze.py              # POST /analyze  (runs all tools, returns findings)
          ela.py  metadata.py  security.py  location.py  device.py  report.py
      services/
        forensics/                # ela, noise, clone_detect, jpeg_quality, ghosts, pca, ...
        security/                 # magic_bytes, trailing_data, stego, payload_scan
        ai_detect/                # ONNX / PyTorch AI-image detector, c2pa
        location/                 # exif_gps, nominatim, ocr (tesseract), gemini, wikipedia, cross_check
        device/                   # model lookup, launch date, endoflife, nvd, cisa_kev
        reverse_search/           # temp upload + Lens / Yandex / TinEye / Bing links
        scoring.py                # Combines findings into the risk score
        report_pdf.py
      schemas/                    # Pydantic models (Finding, AnalysisResult, ...)
      core/                       # file validation, size limits, cache, logging
    tests/                        # pytest, with sample images
  docker-compose.yml              # frontend + backend + redis (+ postgres later)
  PLAN.md
```

Every analysis returns the same shape, so the dashboard and PDF report can treat them all alike. It is defined once in Pydantic and the TypeScript type is generated from it:

```python
class Finding(BaseModel):
    tool: str                      # "ela", "trailing-data", ...
    severity: Literal["info", "low", "medium", "high", "critical"]
    title: str
    detail: str
    evidence: dict | None = None   # image URL, raw data, source links
```

Main API endpoints (all return `Finding` lists plus tool-specific data):

| Endpoint | Does |
|---|---|
| `POST /api/analyze` | Runs every check and returns the combined result and risk score |
| `POST /api/ela`, `/metadata`, `/noise`, `/clone` | Individual forensic tools |
| `POST /api/security` | File-type truth, trailing data, stego, payload scan |
| `POST /api/location` | GPS + landmark + Wikipedia + cross-check |
| `POST /api/device` | Phone model, launch date, support status, CVEs |
| `POST /api/reverse-search` | Temp link + search URLs |
| `POST /api/report` | PDF case report |

---

## 5. Build phases

| Phase | Deliverable |
|---|---|
| **1. Foundation** | Next.js + TS + Tailwind + shadcn setup, FastAPI project (uv, Pydantic, `/health`, `/api/analyze` stub), Docker Compose, OpenAPI → TypeScript type generation, dark cyber theme, upload page, image viewer with zoom/pan, Zustand store. |
| **2. FotoForensics parity** | ELA, metadata, JPEG quality estimate, hidden pixels, ICC, digest (hashes), strings. |
| **3. Advanced forensics** | Noise, copy-move, luminance gradient, PCA, JPEG ghosts, thumbnail mismatch, histograms, GPS map. |
| **4. Security intelligence** | Magic-byte check, trailing data/polyglots, stego (LSB/chi-square/RS), payload scan, pHash, VirusTotal lookup. |
| **5. AI and authenticity** | AI-image detector (ONNX), C2PA, AI-tool metadata signatures. |
| **5b. Location intelligence** | GPS map + reverse geocoding (done), local Tesseract OCR (backend done), Gemini place detection on click, Wikipedia info + related photos, EXIF-vs-content location cross-check, one-click reverse image search. |
| **5c. Device intelligence** | Phone model detection, launch date and age, software support status (endoflife.date), CVE lookup (NVD + CISA KEV + vendor bulletins), photo-date vs launch-date cross-check. |
| **5d. Bring-your-own-key settings** | Settings panel (OpenAI / Anthropic / Gemini / VirusTotal keys), per-request key header, key test button, AI summary and place-guess features, prompt-injection safe prompts. |
| **6. Reports and accounts** | Risk score engine, PDF case report, login, saved case history, deploy (Vercel). |
| **7. Core intelligence upgrade** | Forensic heatmap → advanced image quality assessment → SAM 2 region analysis → object detection (after the licence choice) → CLIP tags and similar-image search. AI-estimate features follow the rules in section 2. |
| **8. Advanced forensics** | CFA / demosaicing → image splicing → PRNU camera match (reference photos) → AI-generated image detection → AI inpainting detection. Each check says "too compressed" when it cannot work; AI estimates follow the rules in section 2. |
| **9. Investigation and reporting** | Evidence timeline → explainable reports → chain of custody (signed report + trusted timestamp) → scene classification + sun check → landmark second opinion → reverse search results in-app (bring-your-own-key). |

---

## 6. Security of the site itself (important for a cybersecurity tool)

- Limit upload size (e.g. 25 MB, enforced in FastAPI before reading the whole body) and pixel count (`PIL.Image.MAX_IMAGE_PIXELS`) to block decompression bombs.
- Run exiftool and image decoding in the backend container with no network access to internal services, as a non-root user, with a timeout per tool.
- Check file types by magic bytes, never by extension alone.
- Never execute or serve uploaded files as-is; show re-encoded previews only.
- Do not store images by default; delete temp files right after analysis.
- Rate-limit the API routes.
- Strict Content-Security-Policy and security headers.
- Validate all API input with Pydantic (backend) and zod (frontend forms).
- Lock FastAPI CORS to the Vercel frontend origin only (plus localhost in development).

---

## 7. Hosting (free tier)

| Part | Where | Notes |
|---|---|---|
| Frontend (Next.js) | **Vercel Hobby (free)** | Works well. Hobby is for non-commercial use only. |
| Backend (FastAPI) | **Hugging Face Spaces (Docker, free CPU)**: most RAM (around 16 GB) and good for ML. Alternatives: Render free (512 MB RAM, sleeps when idle, slow first request), Fly.io, Railway (trial credit). | Needs a `Dockerfile` that installs exiftool, OpenCV and the model. |
| Database / cache (phase 6) | Supabase or Neon free Postgres; Upstash free Redis | |
| Temporary image storage | Cloudflare R2 free tier | For reverse-search links. |

Why the backend is **not** on Vercel:
- Function size limit (about 250 MB) is too small for OpenCV + SciPy + an AI model.
- No exiftool binary or system packages.
- Request body limit of about 4.5 MB, so real photos fail to upload.
- Short run-time limits, no background workers, and no Redis/Celery.

Free-tier trade-offs to expect: slow cold start after idle time on some hosts, limited CPU, and the AI detector will be slower than on a paid GPU server.
- Keep the VirusTotal key on the user's side or in server env vars, never in client code.
- Keep the Gemini and other API keys in server env vars only; call them from API routes, never from the browser.
- Ask for consent before any image is sent to an outside service (Gemini, reverse search, other LLMs). Strip its metadata first.
- Cache place lookups by image hash so the same image does not use API quota twice.
