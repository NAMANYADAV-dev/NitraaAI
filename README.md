# NetraAI

**Image forensics and security intelligence.** Upload a photo and NetraAI checks whether it was edited, what it hides, and where and how it was taken. *Netra* means "eye" in Sanskrit.

![License: MIT](https://img.shields.io/badge/license-MIT-green)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)
![FastAPI](https://img.shields.io/badge/backend-FastAPI-009688)
![Next.js 16](https://img.shields.io/badge/frontend-Next.js%2016-black)
![Tests: 659 passing](https://img.shields.io/badge/tests-659%20passing-brightgreen)

NetraAI runs more than 15 forensic checks on one photo and explains each answer in plain words. At the end it gives one verdict (**No signs found**, **Suspicious** or **Manipulated**) and a risk score from 0 to 100, with the findings that decided it.

It is free, needs no sign-up, and never stores your photo.

## What it checks

**Metadata: who made the photo, when, where and with what**

| Check | What it tells you |
|---|---|
| EXIF | Camera or phone, lens, settings, date and time (with time zone), editing software, every tag. |
| Composite and File groups | Facts worked out from several tags (megapixels, shutter speed …) and how the picture itself is stored. |
| Maker notes | The camera maker's private block: is it there, and does it match the camera named in EXIF? |
| XMP | Edit history as a timeline (Photoshop, Lightroom …), files pasted in, AI-generated labels (IPTC "trained algorithmic media"), the raw XMP. |
| Phone lookup | Turns a model code like "CPH1809" into "OPPO A5, launched July 2018, latest software ColorOS 6". |
| GPS and address | The position on a map, and its address from OpenStreetMap. |
| Data after the image | Recognises normal phone extras (depth maps, HDR maps, motion photos) and flags anything else hidden after the picture. |

**Pixels: was the picture changed?**

| Check | What it tells you |
|---|---|
| Error level analysis (ELA) | Areas that were saved a different number of times stand out. |
| Noise | Smooth islands in the sensor grain, where something was painted or pasted. |
| Copy-move | The same area appearing twice (cloned to hide or repeat something). |
| JPEG quality | The quality the photo was saved at, and whether its tables match a camera or an editor. |
| JPEG ghosts | Parts that were saved earlier at a different quality. |
| Thumbnail | Whether the small preview inside EXIF still matches the photo. |
| Histogram | Gaps and spikes ("comb") left by brightness or contrast edits. |
| Light direction (gradient) | Objects lit from a different side than the rest. |
| PCA | Colour components that show retouching the eye misses. |

**Hidden content**

| Check | What it tells you |
|---|---|
| Strings | Readable text inside the file: web addresses, code, hidden messages. |
| Hidden pixels | A picture or text hidden under fully transparent pixels, revealed. |
| Text in the photo (OCR) | Signs and labels read in English, Hindi and Punjabi (Tesseract, on our own server). |
| Hashes | MD5, SHA-1 and SHA-256, and whether the file's name matches its real type. |

**Find out more (only when you choose)**

| Tool | What it does |
|---|---|
| Ask AI where this is | Google Gemini guesses the place from the picture alone (metadata removed first). |
| Web search | Makes a clean copy of the photo in your browser, then opens Google Lens, Bing, Yandex or TinEye so you can find where else it appears. |

Accepted files: JPEG, PNG, WebP, GIF, TIFF, BMP and HEIC (iPhone), up to 25 MB.

## Privacy

- **Your photo is never stored.** It is analysed in memory and forgotten when the answer is sent.
- **Your photo leaves our server only if you press "Ask AI where this is"**, and then as a smaller copy with all its hidden data removed. The button explains first that Google's free service may use what is sent.
- **Automatic lookups send short text, never the photo:** the GPS position rounded to about 100 m (for the address), and the phone's make and model (for the phone lookup).
- **The clean copy for Web search is made in your browser.** The search sites get only what you upload to them yourself.
- **No account, no cookies, no analytics, no ads, no tracking.**

The full promise is the website's Privacy page ([`frontend/src/app/privacy/page.tsx`](frontend/src/app/privacy/page.tsx)). Keep it true when the code changes.

## Security built in

Every upload passes a security gate before anything else reads it:

- **Real file type:** checked from the file's first bytes ("magic bytes"), not its name. A program renamed to `.jpg` is rejected.
- **Size limit:** checked while reading, so huge uploads are cut off early.
- **Pixel limit:** stops "decompression bomb" images that expand to gigabytes in memory.
- **Broken files:** rejected before any tool opens them.
- **Safe parsing:** XMP with DOCTYPE or ENTITY declarations is refused (no XML bombs), and every reader has size limits.
- **Rate limiting** per visitor (real IP behind the host's proxy, cannot be faked), at most 2 analyses at once with a time limit each, **CORS** locked to the frontend's address (checked at start-up), and strict **security headers** on the API and the website.
- **Clean errors and logs:** no data from uploads, and no visitor IPs, in replies or logs. API keys are hidden even if the settings are printed.
- **Secret check:** the tests fail if anything that looks like an API key is in a tracked file.

## What is in the project

```
Image_Data_Detection/
  frontend/            Next.js + TypeScript website
  backend/             Python + FastAPI analysis server
    app/core/          security gate, settings, rate limits, HEIC support
    app/services/      forensics/ (every check), location/, device/, scoring
    tests/             pytest tests
  docker-compose.yml   Runs the backend in Docker with one command
  PLAN.md              Features, tech stack and build phases
```

| Part | Tech |
|---|---|
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS 4, Zustand, react-dropzone, Leaflet |
| Backend | Python 3.12+, FastAPI, Pillow, NumPy, exifread, pi-heif, python-magic, Tesseract, exiftool (in Docker) |
| AI | Google Gemini (free tier), only for the place guess and the phone lookup |
| Tooling | uv (Python packages), npm, pytest, ESLint, Docker |

## Run it on your PC

You need **Python 3.12 or newer**, **Node.js 20 or newer**, and **uv** (`pip install uv`).

**1. Backend** (first terminal):

```powershell
cd backend
uv sync
uv run uvicorn app.main:app --reload --no-proxy-headers
```

The server runs at http://localhost:8000. Check http://localhost:8000/health, and see the API docs at http://localhost:8000/docs.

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

## Settings

Both parts read settings from a local file that is **never committed**. Copy the template and edit it:

| Part | Template | Copy to | Main settings |
|---|---|---|---|
| Backend | `backend/.env.example` | `backend/.env` | `ALLOWED_ORIGINS`, `MAX_UPLOAD_MB`, `RATE_LIMIT`, `GEMINI_API_KEY` |
| Frontend | `frontend/.env.example` | `frontend/.env.local` | `NEXT_PUBLIC_API_URL` |

Both work without any copying while developing locally, because the defaults point at `localhost`. Every setting is explained in the templates.

**The AI features need a free Gemini key** from [Google AI Studio](https://aistudio.google.com/apikey). Put it in `backend/.env` as `GEMINI_API_KEY=...`. Without a key, the AI button is hidden and the phone lookup is skipped; every other check works.

**The "Check on VirusTotal" button needs a free VirusTotal key**: make an account at [virustotal.com](https://www.virustotal.com/), copy the API key from your profile, and put it in `backend/.env` as `VIRUSTOTAL_API_KEY=...`. Only the file's SHA-256 is sent, and only when a visitor presses the button. The free (public) API allows 4 lookups a minute and 500 a day and must not be used in commercial products; the server keeps the whole site inside those limits and remembers each answer for an hour. Without a key, the button explains that the check is not set up.

Secret keys go **only** in `backend/.env` (git ignores it) and in your host's secret settings. Never put them in a `NEXT_PUBLIC_` variable, because those are visible to every visitor.

## Tests and checks

```powershell
cd backend
uv run pytest
```

The tests never use the internet: every outside service is replaced by a fake answer.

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

## Deploying

- **Frontend → Vercel (free).** Set `NEXT_PUBLIC_API_URL` to the backend's public address **before** the first build (the website's security rules are built from it).
- **Backend → any host that runs Docker.** The image listens on port `7860` and sets `TRUSTED_PROXY_HOPS=1`. Set `ALLOWED_ORIGINS` to your Vercel address (https, no "/" at the end) and put API keys in the host's secret settings.
- One analysis of a 12 MP photo needs about 0.9 GB of memory (measured), so hosts with 512 MB plans are too small.

The backend cannot run on Vercel itself: exiftool, Tesseract and the image libraries are too large for its serverless functions. PLAN.md section 7 explains why.

## Good to know

- **A verdict is evidence, not proof.** "No signs found" means no check found anything, not that the photo is real. Many apps (WhatsApp, Instagram) remove metadata and recompress photos, which hides traces.
- **AI answers are guesses.** The place guess and the phone lookup can be wrong, and they never change the risk score.

## Licence

[MIT](LICENSE). Use it, change it and share it; keep the copyright notice.
