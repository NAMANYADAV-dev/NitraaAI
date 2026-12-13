<div align="center">

<img src="docs/banner.svg" alt="NetraAI: image forensics and security intelligence" width="100%">

<h3>Every photo leaves a trace. NetraAI reads it.</h3>

<p>Upload a photo and find out whether it was edited, what it hides,<br>where and with what phone it was taken, and whether that phone is still safe.</p>

<p>
  <a href="https://nitraaa-ai.vercel.app"><img src="https://img.shields.io/badge/🌐_Live_demo-nitraaa--ai.vercel.app-0b7a75?style=for-the-badge" alt="Live demo"></a>
  <a href="https://huggingface.co/spaces/tilluu/netraai-api"><img src="https://img.shields.io/badge/🤗_API-Hugging_Face_Space-ff9f1c?style=for-the-badge" alt="API on Hugging Face"></a>
</p>

<p>
  <img src="https://img.shields.io/badge/license-MIT-green" alt="License: MIT">
  <img src="https://img.shields.io/badge/python-3.12%2B-blue" alt="Python 3.12+">
  <img src="https://img.shields.io/badge/backend-FastAPI-009688" alt="FastAPI">
  <img src="https://img.shields.io/badge/frontend-Next.js%2016-black" alt="Next.js 16">
  <img src="https://img.shields.io/badge/tests-1171%20passing-brightgreen" alt="Tests: 1171 passing">
  <img src="https://img.shields.io/badge/photos%20stored-0-0e1630" alt="Photos stored: 0">
</p>

<p>
  <a href="#-see-it">See it</a> ·
  <a href="#-how-it-works">How it works</a> ·
  <a href="#-every-check-by-tab">Checks</a> ·
  <a href="#-verdict-and-risk-score">Verdict</a> ·
  <a href="#-download-report-pdf-and-json">Reports</a> ·
  <a href="#-privacy">Privacy</a> ·
  <a href="#-run-it-on-your-pc">Run it</a> ·
  <a href="#-deploying">Deploy</a>
</p>

</div>

---

<table>
<tr>
<td width="33%" valign="top">

**🔍 20+ forensic checks**<br>
Edits, clones, hidden files and scripts, hidden messages, GPS, text in the photo, chat-app traces: each explained in plain words.

</td>
<td width="33%" valign="top">

**🎯 One clear verdict**<br>
*No signs found*, *Suspicious*, *Manipulated* or *Malicious*, a risk score from 0 to 100, and the findings that decided it, pinned on the photo.

</td>
<td width="33%" valign="top">

**🔒 Nothing kept**<br>
No sign-up, no cookies, no tracking. The photo is analysed in memory and forgotten. Reports are made in your browser.

</td>
</tr>
</table>

*Netra* (नेत्र) means "eye" in Sanskrit.

---

## 📸 See it

<div align="center">
<img src="docs/screenshots/home.webp" alt="NetraAI home page: drop an image to analyse it" width="100%">
<sub><b>Home:</b> drop a photo or choose a file. No sign-up.</sub>
</div>

<br>

<div align="center">
<img src="docs/screenshots/results-overview.webp" alt="Results overview: verdict Suspicious, risk score 52, numbered tags on the photo, all findings" width="100%">
<sub><b>Results:</b> verdict, risk score, what decided it, and every finding numbered on the photo. Download the case as PDF or JSON.</sub>
</div>

<br>

<table>
<tr>
<td width="50%"><img src="docs/screenshots/results-ela.webp" alt="Edits tab with ELA view wiped over the photo"><br><sub><b>Edits:</b> each check's picture wiped over the photo with a slider.</sub></td>
<td width="50%"><img src="docs/screenshots/results-hidden.webp" alt="Hidden data tab: 139 bytes hidden after the end of the image"><br><sub><b>Hidden data:</b> a ZIP glued after the image, found and explained.</sub></td>
</tr>
</table>

<div align="center">
<img src="docs/screenshots/beyond-tools.webp" alt="Six cards: one clear verdict, is the phone still safe, hidden code and files, hidden messages, sent through WhatsApp, nothing kept" width="100%">
<sub><b>Beyond the usual forensics tools:</b> what NetraAI checks that classic tools leave to you.</sub>
</div>

<sub>Screenshots of the live site. The example is an Unsplash photo with a small ZIP file added on purpose, to show the hidden-data check.</sub>

---

## ⚙️ How it works

```mermaid
flowchart LR
    A["📤 You drop a photo"] --> B{"🛡️ Security gate"}
    B -- "wrong type, too big,<br>image bomb, broken" --> X["⛔ Rejected"]
    B -- "safe" --> C["🔬 20+ checks<br>in memory"]
    C --> D["⚖️ Scoring engine"]
    D --> E["📋 Verdict + risk score<br>+ what decided it"]
    E --> F["🖥️ Results screen<br>6 tabs, numbered tags"]
    F --> G["📄 PDF / JSON report<br>(made in your browser)"]
    C -.-> Z["🗑️ Photo forgotten<br>nothing saved"]

    classDef gate fill:#fff4e0,stroke:#ff9f1c,color:#0e1630
    classDef good fill:#e3f3f2,stroke:#0b7a75,color:#0e1630
    classDef bad fill:#fde8e6,stroke:#c93a2b,color:#0e1630
    class B gate
    class C,D,E,F,G good
    class X bad
```

Every finding has a **severity** (Info, Low, Medium, High, Critical), a short title, a plain-English explanation and, when it points at a place in the picture, a **numbered tag** on the photo. The same number is used on the screen, in the PDF and in the JSON.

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
- **Overview:** the verdict, what decided it, every finding (click one to jump to its tab), and a summary card for each group of checks.
- Checks that make a picture (ELA, noise, PCA …) show it **over the photo**, with a slider and a magnifier.
- When a check cannot run on a file (for example hidden-bit tests on a JPEG), the tab says why instead of staying empty.

### The website

| Part | What is there |
|---|---|
| 🏠 **Home** | Drop zone, and an example "print" of a real photo with tags, to show what a result looks like. |
| ⚙️ **How it works** | Four steps with a live list of the checks, and six animated cards: *Beyond the usual forensics tools*. |
| 👁️ **About** | What NetraAI is, real numbers, who it is for (journalists and fact-checkers, investigators and security teams, students and researchers), its promises and its open data sources. |
| 🔒 **Privacy** (`/privacy`) | The full privacy promise in plain words. |

All animations are CSS only, start when you scroll to them, and switch off when your system asks for reduced motion.

---

## 🔬 Every check, by tab

```mermaid
mindmap
  root((NetraAI))
    Camera & file
      EXIF metadata
      Maker notes
      XMP edit history
      IPTC · ICC · comments
      Content Credentials C2PA
      Device and phone security
      Thumbnail
      JPEG quality
      Hashes and VirusTotal
    Edits
      ELA
      Noise
      Copy-move
      JPEG ghosts
      Light direction
      PCA
      Histogram
      Colours
    Hidden data
      Files and scripts
      Hidden pixels
      Hidden bits
      Chat-app traces
    Location
      GPS and address
      Text in the photo OCR
      Web search
      Ask AI where this is
    Compare
      Two images side by side
```

<details open>
<summary><b>📷 Camera & file</b> — <i>who made it, when, with what?</i></summary>
<br>

| Check | What it tells you |
|---|---|
| **Metadata (EXIF)** | Camera or phone, lens, settings, date and time (with time zone), the program that last saved it, and every tag. |
| **Composite and File groups** | Facts worked out from several tags (megapixels, shutter speed …), and how the picture itself is stored, even when there is no EXIF. |
| **Maker notes** | The camera maker's private block: is it there, and does its signature match the brand named in EXIF? |
| **XMP** | Edit history as a timeline (Photoshop, Lightroom …), files pasted in, the AI-generated label, and the raw XMP. Read safely (no XML bombs). |
| **IPTC, ICC, JPEG comment** | Captions, credits, copyright and place; the colour profile; comments left by programs (e.g. PHP's GD library after a website resized it, or GIMP). |
| **Content Credentials (C2PA)** | The signed record cameras, editors and AI tools put in a file: who signed it, whether AI made it, and whether it was changed after signing. |
| **Device** | The phone that took it, and **phone security from public facts**: does the phone and its iOS / Android version still get security updates (endoflife.date), how many **known security bugs (CVEs)** that version has (NVD), and how many are **used in real attacks** (CISA KEV). These facts never change the risk score. |
| **Thumbnail** | Whether the small preview stored inside EXIF still matches the photo. |
| **JPEG quality** | The quality it was last saved at, and whether its tables come from a camera or an editor. |
| **Hashes** | MD5, SHA-1, SHA-256, "looks the same" fingerprints (pHash, dHash, aHash), whether the extension matches the real type, and an optional **Check on VirusTotal** button (sends only the SHA-256, only when you press it). |

</details>

<details open>
<summary><b>✂️ Edits</b> — <i>was the picture changed?</i></summary>
<br>

| Check | What it tells you |
|---|---|
| **ELA (error level analysis)** | Areas saved a different number of times stand out as brighter. |
| **Noise** | Smooth islands in the sensor grain, where something was painted or pasted in. |
| **Copy-move** | The same area appearing twice in one photo (cloned to hide or repeat something). |
| **JPEG ghosts** | Parts that were saved earlier at a different quality from the rest. |
| **Light direction (gradient)** | Which way the light falls, to spot objects lit from a different side. |
| **PCA** | Colour components that show retouching the eye misses. |
| **Histogram** | Gaps and spikes ("comb") left by brightness, contrast or levels edits. |
| **Colours** | Views made in your browser to help you look: a level sweep (with Play), single colours, hue / saturation / value. They decide nothing. |

</details>

<details open>
<summary><b>🕵️ Hidden data</b> — <i>what is hiding inside the file?</i></summary>
<br>

| Check | What it tells you |
|---|---|
| **Files & scripts** | Readable text inside the bytes (web addresses, emails, code), **whole files hidden in metadata** (ZIP, Office, scripts: "polyglot" files), base64 payloads, and **bytes after the end of the image**. Normal phone extras there (depth maps, HDR gain maps, motion photos) are recognised and not flagged. |
| **Hidden pixels** | A picture or text hidden under fully transparent pixels, revealed. |
| **Hidden bits (steganography)** | Data hidden in the lowest bit of each pixel: bit-plane pictures, plus chi-square and RS tests. Only for formats where hidden bits survive (PNG, BMP, TIFF …), not JPEG. |
| **Chat-app traces** | Whether the photo passed through **WhatsApp, Facebook, Instagram, Telegram, Signal**, from the marks they leave (file names, stripped metadata, sizes, quality tables). |

</details>

<details open>
<summary><b>📍 Location</b> — <i>where was it taken?</i></summary>
<br>

| Check | What it tells you |
|---|---|
| **GPS** | The position on a map, height, the way the camera pointed, accuracy, GPS time vs camera time (and the time zone worked out from them), and the **address** from OpenStreetMap. |
| **Text in the photo (OCR)** | Signs, boards and plates read in English, Hindi and Punjabi with Tesseract on our own server, drawn as boxes on the photo. |
| **Web search** | Makes a **clean copy** of the photo in your browser (no metadata), then opens Google Lens, Bing, Yandex or TinEye. |
| **Ask AI where this is** *(only when you press it)* | AI guesses the place from the picture alone (metadata removed first), with photos of that place from Wikimedia Commons and a short Wikipedia summary to compare. Clearly labelled as a guess. |

</details>

<details open>
<summary><b>🔁 Compare</b> — <i>how does it differ from another image?</i></summary>
<br>

Drop a second image. NetraAI says whether the two **files** are identical, whether the **pictures** are the same (using the perceptual fingerprints), and if parts were changed it shows a **Differences** picture with the changed areas boxed, plus both files' facts side by side with the differences marked.

</details>

**Accepted files:** JPEG, PNG, WebP, GIF, TIFF, BMP and HEIC (iPhone), up to 25 MB.

---

## ⚖️ Verdict and risk score

```mermaid
flowchart TD
    F["All findings from every check"] --> Q1{"Any Critical finding,<br>or a High one from a<br>hidden-data check?"}
    Q1 -- yes --> M["🔴 Malicious · 80–100"]
    Q1 -- no --> S["Add up the findings' weights<br>(AI answers and phone facts count 0)"]
    S --> R{"Risk score"}
    R -- "60–89" --> MA["🔴 Manipulated"]
    R -- "25–59" --> SU["🟠 Suspicious"]
    R -- "0–24" --> OK["🟢 No signs found"]

    classDef red fill:#fde8e6,stroke:#c93a2b,color:#0e1630
    classDef amber fill:#fff4e0,stroke:#9a5b00,color:#0e1630
    classDef green fill:#e6f4ec,stroke:#177a41,color:#0e1630
    class M,MA red
    class SU amber
    class OK green
```

| Verdict | Score | Means |
|---|---|---|
| 🟢 **No signs found** | 0–24 | No check found anything worth worrying about. *Not* proof the photo is real. |
| 🟠 **Suspicious** | 25–59 | Some things do not fit a photo straight from a camera. |
| 🔴 **Manipulated** | 60–89 | Strong signs the picture was edited. |
| 🔴 **Malicious** | 80–100 | The file hides dangerous content. |

The engine ([`backend/app/services/scoring.py`](backend/app/services/scoring.py)) also names the **1–3 findings that decided it** ("Decided by").

---

## 📄 Download report: PDF and JSON

Both hold only the **important** facts, not every chart and table, and both are **made in your browser** from the result already on screen, so the photo is not sent anywhere again.

| | 📄 **PDF case report** (about 2 pages) | 🧾 **JSON** |
|---|---|---|
| For | People: share, print, attach to a case | Programs and records |
| File facts | Name, size, type, pixels, SHA-256 | Same, plus SHA-1 and MD5 |
| Verdict | Verdict, risk score bar, meaning, "Decided by" | Same |
| Photo | The photo with its numbered tags | Tag positions (0–1 fractions) |
| Findings | Medium, High and Critical explained; Low and Info by title | **Every** finding with its evidence |
| Key facts | Camera, date taken, GPS and address, phone security, hidden data, chat-app traces | Same, plus phone-security counts |
| Limits | Checks that could not run, and why; "not proof"; AI not included | Same |
| Left out | Check pictures, raw tag tables, full bug lists, text dumps | Same (no big image data) |

> [!TIP]
> **Include location** (on by default, shown only when the photo has GPS): turn it off and both files leave out the position, the address, the map link, the GPS findings, and coordinates written inside other findings.

Files are named `netraai-report-<name>-<first 8 of SHA-256>.pdf/.json`; the JSON says `"format": "netraai-report/1"`. Code: [`report-data.ts`](frontend/src/lib/report-data.ts), [`report-pdf.ts`](frontend/src/lib/report-pdf.ts), [`report-json.ts`](frontend/src/lib/report-json.ts). The PDF's built-in fonts only know Western European letters, so other scripts appear as "?" there; the JSON keeps them exactly.

---

## 🤖 How AI is used (and where it is not)

NetraAI's checks are **measurements**, not guesses. AI is used in only two places, and is always labelled:

| AI feature | When | What is sent |
|---|---|---|
| **Ask AI where this is** | Only when you press the button (it warns you first) | A smaller copy of the photo with **all hidden data removed**, plus any text OCR read |
| **Phone lookup** ("CPH1809" → "OPPO A5") | Automatically, when the photo names a phone | Only the make and model text, never the photo |

- AI answers **never change the risk score** and are **not in the PDF or JSON**.
- **Google Gemini (free tier)** by default; if the site owner sets an OpenAI key, OpenAI is used instead.
- The note comparing the photo's date with the phone's launch date uses the AI's launch date, so it is only **Info**.
- There is **no "AI-generated image" detector**: such detectors guess. An AI label is reported only when the file itself says so (XMP / C2PA).

---

## 🔒 Privacy

```mermaid
flowchart LR
    P["📷 Your photo"] --> S["NetraAI server<br>(in memory only)"]
    S -- "GPS rounded to ~100 m" --> O["OpenStreetMap<br>address"]
    S -- "make + model text" --> AI1["AI phone lookup"]
    S -- "OS version text" --> N["endoflife.date · NVD"]
    S -. "only if you press<br>Ask AI: clean small copy" .-> AI2["AI place guess"]
    S -. "only if you press:<br>SHA-256 only" .-> VT["VirusTotal"]
    S --> R["Answer to your browser"]
    R --> D["🗑️ Photo forgotten"]

    classDef me fill:#e3f3f2,stroke:#0b7a75,color:#0e1630
    class P,S,R,D me
```

- **Your photo is never stored.** It is analysed in memory and forgotten when the answer is sent.
- **It leaves our server only if you press "Ask AI where this is"**, and then as a smaller copy with all hidden data removed.
- **Automatic lookups send short text, never the photo.**
- **Reports and the Web search clean copy are made in your browser.**
- **No account, no cookies, no analytics, no ads, no tracking.**

The full promise is the website's Privacy page ([`frontend/src/app/privacy/page.tsx`](frontend/src/app/privacy/page.tsx)). Keep it true when the code changes.

---

## 🛡️ Security built in

| Layer | What it stops |
|---|---|
| **Real file type** (magic bytes, not the name) | A program renamed to `.jpg` |
| **Size limit**, checked while reading | Huge uploads (cut off early) |
| **Pixel limit** | "Decompression bomb" images that expand to gigabytes |
| **Broken-file check** | Damaged files reaching the tools |
| **Safe parsing** | XML bombs in XMP (DOCTYPE / ENTITY refused); every reader has size limits |
| **Origin guard** ([`origin_guard.py`](backend/app/core/origin_guard.py)) | Other websites using the API: `/api` requests from a site not in `ALLOWED_ORIGINS` get 403 inside our server, even where the host's proxy loosens CORS |
| **Rate limits** + 2 analyses at once + time limits + daily caps | Floods, and running up the AI / VirusTotal / NVD limits. Real IP read safely behind the proxy |
| **CORS + security headers** | Browsers reading answers on other sites; clickjacking; sniffing |
| **Clean errors and logs** | Upload data or visitor IPs leaking into replies or logs; keys hidden even if settings are printed |
| **Outside text = plain text** | HTML or script from NVD, Wikipedia, AI answers running in the page |
| **Secret check** in the tests | An API key committed by mistake |

---

## 🌍 Outside data sources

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

## 🏗️ Architecture

```mermaid
flowchart LR
    U["👤 Visitor's browser"] -- "opens the site" --> V["▲ Vercel<br>Next.js frontend<br>nitraaa-ai.vercel.app"]
    U -- "photo (HTTPS)" --> H["🤗 Hugging Face Space<br>Docker · FastAPI backend<br>tilluu-netraai-api.hf.space"]
    H -- "result" --> U
    H --> T["exiftool · Tesseract OCR<br>Pillow · NumPy · c2pa"]
    H -.-> EXT["OpenStreetMap · endoflife.date<br>NVD · CISA · Wikimedia<br>Gemini · VirusTotal"]

    classDef fe fill:#f7f8fc,stroke:#0e1630,color:#0e1630
    classDef be fill:#fff4e0,stroke:#ff9f1c,color:#0e1630
    class V fe
    class H,T be
```

The browser talks to the backend directly. The website knows the backend's address from `NEXT_PUBLIC_API_URL`; the backend only accepts the website listed in `ALLOWED_ORIGINS`.

<details>
<summary><b>📁 Project layout</b></summary>
<br>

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
    app/core/                    security gate, origin guard, settings, rate limits, HEIC
    app/schemas/                 the shape of every API answer
    app/services/
      forensics/                 every pixel, metadata and hidden-data check
      location/                  GPS, address, OCR, AI place guess, Wikipedia, Commons
      device/                    phone lookup, OS version, updates, CVEs, date note
      security/                  Content Credentials (C2PA), VirusTotal
      scoring.py                 verdict and risk score
    tests/                       pytest tests (no internet needed)
  docs/                          README banner and screenshots
  docker-compose.yml             runs the backend in Docker with one command
  PLAN.md                        features, tech stack and build phases
```

| Part | Tech |
|---|---|
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS 4, Zustand, react-dropzone, Leaflet, jsPDF (loaded only when you download a PDF) |
| Backend | Python 3.12+, FastAPI, Pillow, NumPy, exifread, pi-heif, python-magic, c2pa, Tesseract, exiftool (in Docker) |
| AI | Google Gemini (free tier) by default, OpenAI optional; only for the place guess and the phone lookup |
| Tooling | uv (Python packages), npm, pytest, ESLint, Docker |

</details>

<details>
<summary><b>🔌 API endpoints</b></summary>
<br>

Interactive docs at `http://localhost:8000/docs` while the backend runs locally (hidden on the live server).

| Method | Path | What it does |
|---|---|---|
| `GET` | `/health` | Is the server up? (not rate-limited, not origin-checked) |
| `POST` | `/api/analyze` | Runs every check on one image; returns findings, verdict and each check's result |
| `POST` | `/api/compare` | Compares two images |
| `GET` / `POST` | `/api/place-guess/available`, `/api/place-guess` | Is the AI place guess set up? / Ask AI where this is |
| `POST` | `/api/place-photos` | Wikimedia Commons photos of a named place |
| `POST` | `/api/place-summary` | Short Wikipedia summary of a named place |
| `GET` / `POST` | `/api/virustotal/available`, `/api/virustotal` | Is VirusTotal set up? / Look up one SHA-256 |

Answer shapes: [`frontend/src/types/api.ts`](frontend/src/types/api.ts) and [`backend/app/schemas`](backend/app/schemas).

</details>

---

## 💻 Run it on your PC

You need **Python 3.12+**, **Node.js 20+** and **uv** (`pip install uv`).

**1. Backend** (first terminal):

```powershell
cd backend
uv sync
uv run uvicorn app.main:app --reload --no-proxy-headers
```

Runs at http://localhost:8000 (check http://localhost:8000/health).

**2. Frontend** (second terminal):

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:3000.

<details>
<summary><b>Optional extras: OCR, full metadata, Docker</b></summary>
<br>

- **Text in photos (OCR):** install [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) and tick Hindi and Punjabi. Without it, the Text tab says OCR is not available.
- **Full metadata:** install [exiftool](https://exiftool.org/). Without it, metadata still works through exifread.

The Docker image has both. To run the backend in Docker (Docker Desktop running, from the project root):

```powershell
docker compose up --build
```

</details>

<details>
<summary><b>🔑 Settings and API keys</b></summary>
<br>

Both parts read settings from a local file that is **never committed**. Copy the template and edit it:

| Part | Template | Copy to | Main settings |
|---|---|---|---|
| Backend | `backend/.env.example` | `backend/.env` | `ALLOWED_ORIGINS`, `MAX_UPLOAD_MB`, `RATE_LIMIT`, keys below, an `…_ENABLED` switch per outside service |
| Frontend | `frontend/.env.example` | `frontend/.env.local` | `NEXT_PUBLIC_API_URL` |

Both work without copying anything while developing locally (defaults point at `localhost`). Every setting is explained in the templates.

**All optional; every check that does not need one works without them:**

| Setting | Gets you | Where | Without it |
|---|---|---|---|
| `GEMINI_API_KEY` | AI place guess and phone lookup (free) | [Google AI Studio](https://aistudio.google.com/apikey) | AI button hidden, phone lookup skipped |
| `OPENAI_API_KEY` | OpenAI (paid) instead of Gemini for the same two features | [OpenAI platform](https://platform.openai.com/api-keys) | Gemini is used |
| `VIRUSTOTAL_API_KEY` | "Check on VirusTotal" (4 a minute, 500 a day; the server keeps the site inside those) | Your profile at [virustotal.com](https://www.virustotal.com/) | The button says it is not set up |
| `NVD_API_KEY` | Higher limits for the known-bug lookups | [NVD key request](https://nvd.nist.gov/developers/request-an-api-key) | Works, slower under load |
| `WIKIMEDIA_CONTACT` | Place photos and Wikipedia summary after "Ask AI" (not a key: a project link or email Wikimedia's rules require) | Your GitHub repo link | Those two stay off |

> [!WARNING]
> Secret keys go **only** in `backend/.env` (git ignores it) and in your host's secret settings. **Never** put them in a `NEXT_PUBLIC_` variable: those are visible to every visitor.

</details>

<details>
<summary><b>🧪 Tests and checks</b></summary>
<br>

```powershell
cd backend
uv run pytest
```

About 1,170 tests. They never use the internet: every outside service is replaced by a fake answer. One of them fails if anything that looks like a secret key is in a tracked file.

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

</details>

---

## 🚀 Deploying

The live site runs on two free hosts:

| | Frontend | Backend |
|---|---|---|
| **Host** | [Vercel](https://vercel.com) | [Hugging Face Spaces](https://huggingface.co/spaces) (Docker, CPU basic) |
| **Live** | [nitraaa-ai.vercel.app](https://nitraaa-ai.vercel.app) | [tilluu-netraai-api.hf.space](https://tilluu-netraai-api.hf.space/health) |
| **Source** | `frontend/` (Root Directory) | contents of `backend/` + a Space `README.md` with `sdk: docker`, `app_port: 7860` |
| **Settings** | `NEXT_PUBLIC_API_URL` = the Space's address | Variable `ALLOWED_ORIGINS` = the Vercel address; Secrets: the API keys and `WIKIMEDIA_CONTACT` |

<details>
<summary><b>Step by step</b></summary>
<br>

1. **Backend:** create a Space (SDK **Docker**, template **Blank**, **CPU basic**, **Public**: the browser calls it directly). Push the backend files into it. The Dockerfile already listens on `7860`, runs as uid 1000 and sets `TRUSTED_PROXY_HOPS=1`.
2. In the Space's **Settings → Variables and secrets**, add `ALLOWED_ORIGINS` (https, no "/" at the end) and the keys as **secrets**. Until `ALLOWED_ORIGINS` is set, the server stops at start-up on purpose.
3. **Frontend:** import the GitHub repo in Vercel, choose **Import single project** for `frontend` (not "Services"), and set `NEXT_PUBLIC_API_URL` **before** the first build (the site's security rules are built from it).
4. If the Vercel address differs from `ALLOWED_ORIGINS`, change the Space's variable to match. Check `/health`, then analyse a photo on the site.

</details>

- One analysis of a 12 MP photo needs about 0.9 GB of memory, so hosts with 512 MB plans are too small.
- A free Space sleeps when unused; the first visitor after that waits about a minute.
- The backend cannot run on Vercel itself: exiftool, Tesseract and the image libraries are too large for its serverless functions (PLAN.md section 7).

---

## 💡 Good to know

> [!IMPORTANT]
> **A verdict is evidence, not proof.** "No signs found" means no check found anything, not that the photo is real. Many apps (WhatsApp, Instagram) remove metadata and recompress photos, which hides traces; NetraAI tells you when it sees their marks.

- **AI answers are guesses.** They are labelled, never change the risk score, and are not in the reports.
- **Phone security facts describe the software written in the photo**, at the time it was taken. The phone may have been updated since.

---

<div align="center">

**[MIT licence](LICENSE)** · use it, change it and share it; keep the copyright notice.

Example photos from [Unsplash](https://unsplash.com) ([credits](frontend/src/assets/demo/CREDITS.md)) · Map data © OpenStreetMap contributors

<sub>Made with 👁️ by the NetraAI team</sub>

</div>
