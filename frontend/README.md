# NetraAI website (frontend)

This folder is the NetraAI website: Next.js 16, React 19, TypeScript and Tailwind CSS 4.

**Read the main [README](../README.md) first.** It explains what NetraAI does, every check, privacy, settings and how to run the whole project.

## Run it

The backend must be running too (see the main README).

```powershell
npm install
npm run dev
```

Open http://localhost:3000. Without settings it talks to the backend at `http://localhost:8000`; to change that, copy `.env.example` to `.env.local` and set `NEXT_PUBLIC_API_URL`.

| Command | What it does |
|---|---|
| `npm run dev` | Development server with live reload |
| `npm run build` | Production build |
| `npm run start` | Serve the production build |
| `npm run lint` | ESLint |
| `npx tsc --noEmit` | Type check |

## Where things are

| Folder | What is in it |
|---|---|
| `src/app/` | Pages: home (`page.tsx`) and `privacy/`; global styles and animations in `globals.css` |
| `src/components/sections/` | How it works, Beyond the usual tools, About |
| `src/components/results/` | Results screen, image stage, Download report (PDF / JSON) |
| `src/components/tools/` | One panel per check (Metadata, ELA, Compare …) |
| `src/lib/` | Result tabs, tag positions, verdict words, report builders |
| `src/types/api.ts` | The API's data shapes, kept in step with `backend/app/schemas` |
| `src/assets/demo/` | Example photos from Unsplash (credits in `CREDITS.md`) |

`AGENTS.md` here is written by `next dev` for coding assistants.
