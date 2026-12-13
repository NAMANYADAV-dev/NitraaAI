# NetraAI

**Image forensics and security intelligence.** Upload a photo, and NetraAI tells you whether it was edited, what it hides, where and with what phone it was taken, and whether that phone is still safe. *Netra* (नेत्र) means "eye" in Sanskrit.

![License: MIT](https://img.shields.io/badge/license-MIT-green)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)
![FastAPI](https://img.shields.io/badge/backend-FastAPI-009688)
![Next.js 16](https://img.shields.io/badge/frontend-Next.js%2016-black)
![Tests: 1157 passing](https://img.shields.io/badge/tests-1157%20passing-brightgreen)

NetraAI runs **more than 20 checks** on one photo and explains every answer in plain words. At the end it gives **one verdict** and a **risk score from 0 to 100**, names the findings that decided it, and lets you download the case as a **PDF report** or **JSON**.

It is free, needs no sign-up, and **never stores your photo**.

---

## Contents

1. [How it works in 30 seconds](#how-it-works-in-30-seconds)
2. [The website](#the-website)
3. [Every check, by tab](#every-check-by-tab)
4. [Verdict and risk score](#verdict-and-risk-score)
5. [Download report: PDF and JSON](#download-report-pdf-and-json)
6. [How AI is used (and where it is not)](#how-ai-is-used-and-where-it-is-not)
7. [Privacy](#privacy)
8. [Security built in](#security-built-in)
9. [Outside data sources](#outside-data-sources)
10. [Project layout](#project-layout)
11. [API](#api)
12. [Run it on your PC](#run-it-on-your-pc)
13. [Settings](#settings)
14. [Tests and checks](#tests-and-checks)
15. [Deploying](#deploying)
16. [Good to know](#good-to-know)
17. [Licence and credits](#licence-and-credits)

---

## How it works in 30 seconds

```
 You drop a photo
        │
        ▼
 Security gate ── wrong type, too big, "image bomb", broken file? ──► rejected
        │
        ▼
 20+ checks run in memory (metadata, pixels, hidden data, location, phone)
        │
        ▼
 Scoring engine ──► one verdict + risk score + the 1–3 findings that decided it
        │
        ▼
 Results screen: the photo with numbered tags, 6 tabs of detail,
 optional extra tools, and "Download report" (PDF / JSON)
        │
        ▼
 The photo is forgotten. Nothing is saved.
```

Every finding has a **severity** (Info, Low, Medium, High, Critical), a short title, a plain-English explanation, and, when it points at a place in the picture, a **numbered tag** on the photo. The same number is used on the screen, in the PDF and in the JSON.

---

## The website

One page with three sections, plus a Privacy page:

| Part | What is there |
|---|---|
| **Home** | Drop zone (or "Choose an image"), and an example "print" of a real photo with tags, to show what a result looks like. |
| **How it works** | Three steps with a live list of the checks ticking through, and six animated cards: *Beyond the usual forensics tools* (one-word verdict, phone security, hidden files and scripts, hidden messages, chat-app traces, privacy). |
| **About** | What NetraAI is, real numbers (20+ checks, 1150+ tests, 0 photos stored, 0 trackers), who it is for (journalists and fact-checkers, investigators and security teams, students and researchers), its promises, and the open data sources it uses. |
| **Privacy** (`/privacy`) | The full privacy promise in plain words. |

All animations are CSS only, start when you scroll to them, and switch off when your system asks for reduced motion.

### The results screen

```
┌ case header: file name, size, verdict, risk score, [Analyse another image] ┐
│              Download report: [Include location]  [PDF]  [JSON]            │
├ Overview │ Camera & file │ Edits │ Hidden data │ Location │ Compare ───────┤
│            sub-tabs of the chosen group                                    │
├───────────────────────────────┬────────────────────────────────────────────┤
│ the photo (stays in view)     │ details of the chosen check                │
│ numbered tags, slider to wipe │                                            │
│ a check's picture over it,    │                                            │
│ magnifier                     │                                            │
└───────────────────────────────┴────────────────────────────────────────────┘
```

- **6 main tabs**, each answering one question, with **sub-tabs** for the single checks (22 views in all). A dot on a tab means it has findings.
- **Overview** shows the verdict, what decided it, every finding (click one to jump to its tab), and a summary card for each group of checks.
- Checks that make a picture (ELA, noise, PCA …) show it **over the photo**, with a slider to wipe between the two and a magnifier.
- When a check cannot run on a file (for example hidden-bit tests on a JPEG), the tab says why instead of staying empty.

---

## Every check, by tab

### Camera & file — *who made it, when, with what?*

| Check | What it tells you |
|---|---|
| **Metadata (EXIF)** | Camera or phone, lens, settings, date and time (with time zone), the program that last saved it, and every tag. |
| **Composite and File groups** | Facts worked out from several tags (megapixels, shutter speed …), and how the picture itself is stored (encoding, bits, colour components), even when there is no EXIF. |
| **Maker notes** | The camera maker's private block: is it there, and does its signature match the brand named in EXIF? A wrong or missing block means edited or re-saved metadata. |
| **XMP** | Edit history as a timeline (Photoshop, Lightroom …), files pasted in, the AI-generated label (IPTC "trained algorithmic media"), and the raw XMP. Read safely (no XML bombs). |
| **IPTC, ICC, JPEG comment** | Captions, credits, copyright and place written by agencies and apps; the colour profile; and comments left by programs (e.g. PHP's GD library after a website resized it, or GIMP). |
| **Content Credentials (C2PA)** | The signed record cameras, editors and AI tools (Adobe, OpenAI, Google, Samsung, Leica …) put in a file: who signed it, whether AI made it, and whether it was changed after signing. |
| **Device** | The phone that took it, and **phone security from public facts**: does the phone and its iOS / Android version still get security updates (endoflife.date), how many **known security bugs (CVEs)** that version has (NVD), and how many of them are **used in real attacks** (CISA KEV). These facts never change the risk score. |
| **Thumbnail** | Whether the small preview stored inside EXIF still matches the photo. A different preview means the photo was changed after it was taken. |
| **JPEG quality** | The quality the photo was last saved at, and whether its tables come from a camera or an editor. |
| **Hashes** | MD5, SHA-1 and SHA-256 of the exact file, "looks the same" fingerprints of the picture (pHash, dHash, aHash), whether the file name's extension matches its real type, and an optional **Check on VirusTotal** button (sends only the SHA-256, only when you press it). |

### Edits — *was the picture changed?*

| Check | What it tells you |
|---|---|
| **ELA (error level analysis)** | Areas saved a different number of times stand out as brighter. |
| **Noise** | Smooth islands in the sensor grain, where something was painted or pasted in. |
| **Copy-move** | The same area appearing twice in one photo (cloned to hide or repeat something). |
| **JPEG ghosts** | Parts that were saved earlier at a different quality from the rest. |
| **Light direction (gradient)** | A view of which way the light falls, to spot objects lit from a different side. |
| **PCA** | Colour components that show retouching the eye misses. |
| **Histogram** | Gaps and spikes ("comb") left by brightness, contrast or levels edits. |
| **Colours** | Views made in your browser to help you look: a level sweep (with Play), single colours, hue / saturation / value. They help a person see; they decide nothing. |

### Hidden data — *what is hiding inside the file?*

| Check | What it tells you |
|---|---|
| **Files & scripts** | Readable text inside the bytes (web addresses, emails, code), **whole files hidden in metadata** (ZIP, Office, scripts — "polyglot" files), base64 payloads, and **bytes after the end of the image**. Normal phone extras there (depth maps, HDR gain maps, motion photos) are recognised and not flagged. |
| **Hidden pixels** | A picture or text hidden under fully transparent pixels, revealed. |
| **Hidden bits (steganography)** | Data hidden in the lowest bit of each pixel: bit-plane pictures to look at, plus chi-square and RS tests. Only for formats where hidden bits can survive (PNG, BMP, TIFF …), not JPEG. |
| **Chat-app traces** | Whether the photo passed through **WhatsApp, Facebook, Instagram, Telegram, Signal**, from the marks they leave (file names, stripped metadata, sizes, quality tables). Shown in the Metadata tab and the Overview. |

### Location — *where was it taken?*

| Check | What it tells you |
|---|---|
| **GPS** | The position on a map, height, the way the camera pointed, accuracy, GPS time vs camera time (and the time zone worked out from them), and the **address** from OpenStreetMap. |
| **Text in the photo (OCR)** | Signs, boards and plates read in English, Hindi and Punjabi with Tesseract on our own server, drawn as boxes on the photo. |
| **Web search** | Makes a **clean copy** of the photo in your browser (no metadata), then opens Google Lens, Bing, Yandex or TinEye so you can find where else it appears. |
| **Ask AI where this is** *(only when you press it)* | AI guesses the place from the picture alone (metadata removed first), with photos of that place from Wikimedia Commons and a short Wikipedia summary to compare. Clearly labelled as a guess. |

### Compare — *how does it differ from another image?*

Drop a second image. NetraAI says whether the two **files** are identical, whether the **pictures** are the same (using the perceptual fingerprints), and if parts were changed it shows a **Differences** picture with the changed areas boxed, plus both files' facts side by side (size, type, JPEG quality, camera, date, last app) with the differences marked.

Accepted files: **JPEG, PNG, WebP, GIF, TIFF, BMP and HEIC** (iPhone), up to 25 MB.

---

## Verdict and risk score

The scoring engine ([`backend/app/services/scoring.py`](backend/app/services/scoring.py)) reads every finding and gives one answer:

| Verdict | Score | When |
|---|---|---|
| **No signs found** | 0–24 | No check found anything worth worrying about. Not proof the photo is real. |
| **Suspicious** | 25–59 | Some things do not fit a photo straight from a camera. |
| **Manipulated** | 60–89 | Strong signs the picture was edited. |
| **Malicious** | 80–100 | The file hides dangerous content (any Critical finding, or a High one from a hidden-data check). |

It also names the **1–3 findings that decided it** ("Decided by"). Facts about the phone and anything from AI **never** change the score.

---

## Download report: PDF and JSON

On the results screen, **Download report** gives two files. Both hold only the **important** facts, not every chart and table, and both are **made in your browser** from the result already on screen, so the photo is not sent anywhere again.

| | **PDF case report** (about 2 pages) | **JSON** |
|---|---|---|
| For | People: share, print, attach to a case | Programs and records |
| File facts | Name, size, type, size in pixels, SHA-256 | Same, plus SHA-1 and MD5 |
| Verdict | Verdict, risk score bar, meaning, "Decided by" | Same |
| Photo | The photo with its numbered tags | Tag positions (0–1 fractions) |
| Findings | Medium, High and Critical explained; Low and Info by title | **Every** finding with its evidence |
| Key facts | Camera, date taken, GPS and address, phone security, hidden data, chat-app traces | Same, plus phone-security counts |
| Limits | Checks that could not run, and why; "not proof"; AI not included | Same |
| Left out | Check pictures, raw tag tables, full bug lists, text dumps | Same (no big image data) |

**Include location** (on by default, shown only when the photo has GPS): turn it off and both files leave out the position, the address, the map link, the GPS findings, and coordinates written inside other findings.

Files are named `netraai-report-<name>-<first 8 of SHA-256>.pdf/.json`. The JSON has `"format": "netraai-report/1"` so programs know the layout. Code: [`frontend/src/lib/report-data.ts`](frontend/src/lib/report-data.ts), [`report-pdf.ts`](frontend/src/lib/report-pdf.ts), [`report-json.ts`](frontend/src/lib/report-json.ts).

> The PDF uses built-in fonts that only know Western European letters, so other scripts (a Hindi file name, for example) appear as "?" in the PDF. The JSON keeps them exactly.

---

## How AI is used (and where it is not)

NetraAI's checks are **measurements**, not guesses. AI is used in only two places, and is always labelled:

| AI feature | When | What is sent |
|---|---|---|
| **Ask AI where this is** | Only when you press the button (it warns you first) | A smaller copy of the photo with **all hidden data removed**, plus any text OCR read |
| **Phone lookup** (model code → name, e.g. "CPH1809" → "OPPO A5") | Automatically, when the photo names a phone | Only the make and model text, never the photo |

- AI answers **never change the risk score** and are **not in the PDF or JSON report**.
- The provider is **Google Gemini (free tier)** by default. If the site owner sets an OpenAI key, OpenAI (paid) is used instead; nothing else changes.
- A note comparing the photo's date with the phone's launch date uses the AI's launch date, so it is shown only as **Info**.
- There is **no "AI-generated image" detector**: such detectors guess, and NetraAI does not show guesses as facts. An AI label is reported only when the file itself says so (XMP / C2PA).

---

## Privacy

- **Your photo is never stored.** It is analysed in memory and forgotten when the answer is sent.
- **Your photo leaves our server only if you press "Ask AI where this is"**, and then as a smaller copy with all its hidden data removed. The button explains first that the AI service may use what is sent.
- **Automatic lookups send short text, never the photo:** the GPS position rounded to about 100 m (for the address), the phone's make and model (for the phone lookup), and the software version (for the security-update and bug lookups).
- **VirusTotal gets only the SHA-256 fingerprint**, and only when you press its button.
- **Reports and the Web search clean copy are made in your browser.** The search sites get only what you upload to them yourself.
- **No account, no cookies, no analytics, no ads, no tracking.**

The full promise is the website's Privacy page ([`frontend/src/app/privacy/page.tsx`](frontend/src/app/privacy/page.tsx)). Keep it true when the code changes.

---

## Security built in

Every upload passes a security gate before anything else reads it:

- **Real file type:** checked from the file's first bytes ("magic bytes"), not its name. A program renamed to `.jpg` is rejected.
- **Size limit:** checked while reading, so huge uploads are cut off early.
- **Pixel limit:** stops "decompression bomb" images that expand to gigabytes in memory.
- **Broken files:** rejected before any tool opens them.
- **Safe parsing:** XMP with DOCTYPE or ENTITY declarations is refused (no XML bombs), and every reader has size limits.
- **Rate limiting** per visitor (real IP behind the host's proxy, cannot be faked), at most 2 analyses at once with a time limit each, site-wide daily caps on paid or limited outside services, **CORS** locked to the frontend's address (checked at start-up), and strict **security headers** on the API and the website.
- **Clean errors and logs:** no data from uploads, and no visitor IPs, in replies or logs. API keys are hidden even if the settings are printed.
- **Outside text is treated as data:** answers from NVD, Wikipedia, AI and others are shown as plain text only, never as HTML.
- **Secret check:** the tests fail if anything that looks like an API key is in a tracked file.

---

## Outside data sources

| Source | Used for | Licence / terms |
|---|---|---|
| [OpenStreetMap Nominatim](https://nominatim.openstreetmap.org/) | Address from a GPS position; map tiles | © OpenStreetMap contributors, ODbL |
| [endoflife.date](https://endoflife.date/) | Does the phone / OS version still get security updates? | MIT |
| [NVD (NIST)](https://nvd.nist.gov/) | Known security bugs (CVEs) in that OS version | Public domain (US government) |
| [CISA KEV](https://www.cisa.gov/known-exploited-vulnerabilities-catalog) | Which of those bugs are used in real attacks | Public domain (US government) |
| [Wikimedia Commons](https://commons.wikimedia.org/) / [Wikipedia](https://www.wikipedia.org/) | Photos and a summary of the AI-guessed place | Each photo's own free licence; CC BY-SA |
| [VirusTotal](https://www.virustotal.com/) | "Has this exact file been seen before?" (on request) | Free public API, not for commercial use |
| Google Gemini / OpenAI | Place guess and phone lookup only | Provider's terms |

---

## Project layout

```
Image_Data_Detection/
  frontend/                      Next.js + TypeScript website
    src/app/                     pages: home (page.tsx), privacy/
    src/components/
      sections/                  How it works, Beyond the usual tools, About
      home/ upload/ layout/      hero, drop zone, header and footer
      results/                   results screen, image stage, Download report
      tools/                     one panel per check (Metadata, ELA, Compare …)
      viewer/ report/ motion/    slider + magnifier, findings list, animations
    src/lib/                     result tabs, markers, verdict words, report builders
    src/types/api.ts             the API's data shapes (kept in step with the backend)
    src/assets/demo/             example photos (Unsplash) + CREDITS.md
  backend/                       Python + FastAPI analysis server
    app/api/routes/              analyze, compare, place-guess, place-photos,
                                 place-summary, virustotal
    app/core/                    security gate, settings, rate limits, HEIC support
    app/schemas/                 the shape of every API answer
    app/services/
      forensics/                 every pixel, metadata and hidden-data check
      location/                  GPS, address, OCR, AI place guess, Wikipedia, Commons
      device/                    phone lookup, OS version, updates, CVEs, date note
      security/                  Content Credentials (C2PA), VirusTotal
      scoring.py                 verdict and risk score
    tests/                       pytest tests (no internet needed)
  docker-compose.yml             runs the backend in Docker with one command
  PLAN.md                        features, tech stack and build phases
```

| Part | Tech |
|---|---|
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS 4, Zustand, react-dropzone, Leaflet, jsPDF (loaded only when you download a PDF) |
| Backend | Python 3.12+, FastAPI, Pillow, NumPy, exifread, pi-heif, python-magic, c2pa, Tesseract, exiftool (in Docker) |
| AI | Google Gemini (free tier) by default, OpenAI optional; only for the place guess and the phone lookup |
| Tooling | uv (Python packages), npm, pytest, ESLint, Docker |

---

## API

The backend's interactive docs are at `http://localhost:8000/docs` while it runs.

| Method | Path | What it does |
|---|---|---|
| `GET` | `/health` | Is the server up? (not rate-limited) |
| `POST` | `/api/analyze` | Runs every check on one uploaded image; returns findings, verdict and each check's result |
| `POST` | `/api/compare` | Compares two uploaded images |
| `GET` / `POST` | `/api/place-guess/available`, `/api/place-guess` | Is the AI place guess set up? / Ask AI where this is |
| `POST` | `/api/place-photos` | Wikimedia Commons photos of a named place |
| `POST` | `/api/place-summary` | Short Wikipedia summary of a named place |
| `GET` / `POST` | `/api/virustotal/available`, `/api/virustotal` | Is VirusTotal set up? / Look up one SHA-256 |

The shapes of every answer are in [`frontend/src/types/api.ts`](frontend/src/types/api.ts) and the backend's [`backend/app/schemas`](backend/app/schemas).

---

## Run it on your PC

You need **Python 3.12 or newer**, **Node.js 20 or newer**, and **uv** (`pip install uv`).

**1. Backend** (first terminal):

```powershell
cd backend
uv sync
uv run uvicorn app.main:app --reload --no-proxy-headers
```

The server runs at http://localhost:8000. Check http://localhost:8000/health.

**2. Frontend** (second terminal):

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:3000.

**Optional extras on your PC:**

- **Text in photos (OCR):** install [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) and tick Hindi and Punjabi. Without it, the Text tab says OCR is not available.
- **Full metadata:** install [exiftool](https://exiftool.org/). Without it, metadata still works through exifread.

The Docker image has both.

### Or run the backend in Docker

With Docker Desktop running, from the project root:

```powershell
docker compose up --build
```

---

## Settings

Both parts read settings from a local file that is **never committed**. Copy the template and edit it:

| Part | Template | Copy to | Main settings |
|---|---|---|---|
| Backend | `backend/.env.example` | `backend/.env` | `ALLOWED_ORIGINS`, `MAX_UPLOAD_MB`, `RATE_LIMIT`, API keys below, an `…_ENABLED` switch for each outside service |
| Frontend | `frontend/.env.example` | `frontend/.env.local` | `NEXT_PUBLIC_API_URL` |

Both work without copying anything while developing locally, because the defaults point at `localhost`. Every setting is explained in the templates.

**API keys (all optional; every check that does not need one works without them):**

| Key | Gets you | Where to get it | Without it |
|---|---|---|---|
| `GEMINI_API_KEY` | AI place guess and phone lookup (free) | [Google AI Studio](https://aistudio.google.com/apikey) | AI button hidden, phone lookup skipped |
| `OPENAI_API_KEY` | Uses OpenAI (paid) instead of Gemini for the same two features | [OpenAI platform](https://platform.openai.com/api-keys) | Gemini is used |
| `VIRUSTOTAL_API_KEY` | The "Check on VirusTotal" button (4 lookups a minute, 500 a day; the server keeps the whole site inside those and remembers answers for an hour) | Your profile at [virustotal.com](https://www.virustotal.com/) | The button says the check is not set up |
| `NVD_API_KEY` | Faster, higher limits for the known-bug lookups | [NVD API key request](https://nvd.nist.gov/developers/request-an-api-key) | Works, but more slowly under load |

Secret keys go **only** in `backend/.env` (git ignores it) and in your host's secret settings. **Never** put them in a `NEXT_PUBLIC_` variable, because those are visible to every visitor.

---

## Tests and checks

```powershell
cd backend
uv run pytest
```

About 1,150 tests. They never use the internet: every outside service is replaced by a fake answer. One of them fails if anything that looks like a secret key is in a tracked file.

```powershell
cd frontend
npx tsc --noEmit
npm run lint
```

**Before each deploy, check the packages for known security holes:**

```powershell
cd frontend
npm audit
```

```powershell
cd backend
uvx pip-audit --disable-pip --no-deps -r requirements-audit.txt
```

(Make `requirements-audit.txt` first with `uv export --no-dev --no-hashes --no-emit-project -o requirements-audit.txt`; it is not committed.) The Docker build also stops if its exiftool is older than 12.38, which had serious holes.

---

## Deploying

- **Frontend → Vercel (free).** Set `NEXT_PUBLIC_API_URL` to the backend's public address **before** the first build (the website's security rules are built from it).
- **Backend → any host that runs Docker.** The image listens on port `7860` and sets `TRUSTED_PROXY_HOPS=1`. Set `ALLOWED_ORIGINS` to your Vercel address (https, no "/" at the end) and put API keys in the host's secret settings.
- One analysis of a 12 MP photo needs about 0.9 GB of memory (measured), so hosts with 512 MB plans are too small.

The backend cannot run on Vercel itself: exiftool, Tesseract and the image libraries are too large for its serverless functions. PLAN.md section 7 explains why.

---

## Good to know

- **A verdict is evidence, not proof.** "No signs found" means no check found anything, not that the photo is real. Many apps (WhatsApp, Instagram) remove metadata and recompress photos, which hides traces; NetraAI tells you when it sees their marks.
- **AI answers are guesses.** The place guess and the phone lookup can be wrong. They are labelled, never change the risk score, and are not in the reports.
- **Phone security facts describe the software written in the photo**, at the time it was taken. The phone may have been updated since.

---

## Licence and credits

[MIT](LICENSE). Use it, change it and share it; keep the copyright notice.

Example photos on the website are from [Unsplash](https://unsplash.com) under the Unsplash License (see [`frontend/src/assets/demo/CREDITS.md`](frontend/src/assets/demo/CREDITS.md)). Map data © OpenStreetMap contributors.
