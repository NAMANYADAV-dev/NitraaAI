# NetraAI

**Image forensics and security intelligence.** Upload a photo and NetraAI checks whether it was edited, what it hides, and where and how it was taken. *Netra* means "eye" in Sanskrit.

> **Status:** Phase 1 is done. Upload, the security checks on every file and the full UI work. The forensic tools (metadata, ELA and the rest) come next, starting with Phase 2. See [PLAN.md](PLAN.md) for the full roadmap.

## What is in the project

```
Image_Data_Detection/
  frontend/            Next.js + TypeScript website (Vercel)
  backend/             Python + FastAPI analysis server (Docker)
  docker-compose.yml   Runs the backend in Docker with one command
  PLAN.md              Features, tech stack and build phases
```

| Part | Tech |
|---|---|
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS 4, Zustand, react-dropzone |
| Backend | Python 3.12+, FastAPI, Uvicorn, Pydantic, Pillow, python-magic, slowapi |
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

### Or run the backend in Docker

With Docker Desktop running, from the project root:

```powershell
docker compose up --build
```

## Settings

Both parts read settings from a local file that is **never committed**. Copy the template and edit it:

| Part | Template | Copy to | Main settings |
|---|---|---|---|
| Backend | `backend/.env.example` | `backend/.env` | `ALLOWED_ORIGINS`, `MAX_UPLOAD_MB`, `RATE_LIMIT`, API keys |
| Frontend | `frontend/.env.example` | `frontend/.env.local` | `NEXT_PUBLIC_API_URL` |

Both work without any copying while developing locally, because the defaults point at `localhost`.

Secret keys (Gemini, VirusTotal and others) go **only** in `backend/.env`. Never put them in a `NEXT_PUBLIC_` variable, because those are visible to every visitor.

## Tests and checks

```powershell
cd backend
uv run pytest
```

```powershell
cd frontend
npx tsc --noEmit
npm run lint
```

## Security built in

Every upload passes a security gate before anything else reads it:

- **Real file type:** checked from the file's first bytes ("magic bytes"), not its name. A program renamed to `.jpg` is rejected.
- **Size limit:** checked while reading, so huge uploads are cut off early.
- **Pixel limit:** stops "decompression bomb" images that expand to gigabytes in memory.
- **Broken files:** rejected before any tool opens them.
- **Rate limiting** per visitor, **CORS** locked to the frontend's address, and strict **security headers** on every response.
- **No storage:** images are analysed in memory and never saved.

## Deploying (free)

- **Frontend → Vercel.** Set `NEXT_PUBLIC_API_URL` to the backend's public address.
- **Backend → a Docker host**, such as Hugging Face Spaces (Docker), Render or Fly.io. The image listens on port `7860`. Set `ALLOWED_ORIGINS` to your Vercel address.

The backend cannot run on Vercel itself: OpenCV, exiftool and the AI models are too large for its serverless functions. PLAN.md section 7 explains why.
