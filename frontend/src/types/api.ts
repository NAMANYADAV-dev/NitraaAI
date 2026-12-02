/**
 * api.ts  -  TypeScript versions of the shapes our backend sends us.
 *
 * WHAT IT DOES:
 *   Describes, in TypeScript, exactly what `POST /api/analyze` returns.
 *   These types mirror the Python models in the backend:
 *       Severity       <->  backend/app/schemas/finding.py   (Severity)
 *       Finding        <->  backend/app/schemas/finding.py   (Finding)
 *       Verdict        <->  backend/app/schemas/analysis.py  (Verdict)
 *       FileInfo       <->  backend/app/schemas/analysis.py  (FileInfo)
 *       AnalysisResult <->  backend/app/schemas/analysis.py  (AnalysisResult)
 *
 * WHY IT IS USEFUL:
 *   Types exist only while we write code (they vanish in the browser).
 *   But the editor then knows every field name, so a typo like
 *   `result.risk_scor` is flagged immediately instead of breaking at runtime.
 *
 * KEEP IN SYNC:
 *   If a backend model changes, change it here too. Later we will generate
 *   this file automatically from FastAPI's OpenAPI spec.
 *
 * NOTE ON NAMES:
 *   Field names stay in snake_case (`risk_score`, `size_bytes`) because that
 *   is exactly what the backend sends in its JSON.
 */

/** How serious a finding is, from harmless to worst. */
export type Severity = "info" | "low" | "medium" | "high" | "critical";

/** The overall conclusion shown to the user as one big label.
 *  "unchecked" = no tool has looked at the image yet (never an all-clear). */
export type Verdict = "unchecked" | "authentic" | "suspicious" | "manipulated" | "malicious";

/** One observation produced by one analysis tool. */
export interface Finding {
  /** Which tool made it, e.g. "ela", "metadata", "trailing-data". */
  tool: string;
  severity: Severity;
  /** Short headline for lists and cards. */
  title: string;
  /** Longer plain-language explanation. */
  detail: string;
  /** Optional extra proof (numbers, offsets, links). `null` = none.
   *  Every tool has different evidence, so the shape is open. */
  evidence: Record<string, unknown> | null;
}

/** Basic facts about the uploaded file. */
export interface FileInfo {
  /** Cleaned filename. Still user-supplied text: never insert it as raw HTML. */
  filename: string;
  size_bytes: number;
  /** REAL type found from magic bytes, e.g. "image/jpeg". */
  mime_type: string;
  /** Image format from Pillow, e.g. "JPEG". `null` if unknown. */
  format: string | null;
  width: number | null;
  height: number | null;
  /** SHA-256 fingerprint of the file (64 hex characters). */
  sha256: string;
}

/** Everything we found out about one image. */
export interface AnalysisResult {
  file: FileInfo;
  findings: Finding[];
  /** 0 = nothing suspicious ... 100 = very dangerous. */
  risk_score: number;
  verdict: Verdict;
  /** ISO date-time text in UTC, e.g. "2026-12-02T16:38:03.774446Z".
   *  It arrives as text; use `new Date(result.analyzed_at)` to get a Date. */
  analyzed_at: string;
}

/** Error body FastAPI sends for 400 / 413 / 415 / 429 responses. */
export interface ApiError {
  detail: string;
}
