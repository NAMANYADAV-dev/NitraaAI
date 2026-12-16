/**
 * FileStructureBox.tsx  -  steganography engine 3 (Structure) on the Files &
 * scripts tab: how the file is built, block by block.
 *
 * WHAT IT SHOWS (from `result.stego_structure`, backend stego_structure.py):
 *   1. Files found by carving (a ZIP, EXE ... starting inside the image data,
 *      between blocks or after the end), and the engine's other warnings
 *      (wrong PNG checksum, bytes between JPEG blocks, big unknown chunk).
 *   1b. What each hidden piece IS (steganography engine 5, Payload): its
 *      kind, size, where it sits and its entropy, with a text preview.
 *   2. Every PNG chunk / JPEG segment in file order, as a compact row of
 *      chips: its type, what it is, its size. Unknown blocks are marked, a
 *      wrong checksum is red. Long files show the first MAX_CHIPS blocks.
 *
 * Colour is never the only signal: unknown and broken blocks also say so in
 * words (title text and a visible mark).
 */

import { SEVERITY } from "@/lib/severity";
import { formatBytes } from "@/lib/format";
import type { AnalysisResult } from "@/types/api";

const MAX_CHIPS = 60;

export default function FileStructureBox({ result }: { result: AnalysisResult }) {
  const structure = result.stego_structure;
  if (!structure?.applicable) return null;
  const pieces = result.stego_payload?.pieces ?? [];
  const payloadAlarm = result.stego_payload?.findings.find((f) => f.severity !== "info");

  const warnings = [...structure.findings.filter((f) => f.severity !== "info"), ...(payloadAlarm ? [payloadAlarm] : [])];
  // Long runs of the same block (a PNG's many IDAT chunks) are shown once, with a count.
  const runs: { kind: string; name: string; size: number; count: number; known: boolean; crcOk: boolean }[] = [];
  for (const block of structure.blocks) {
    const last = runs.at(-1);
    if (last && last.kind === block.kind && block.known && block.crc_ok !== false && last.crcOk) {
      last.count += 1;
      last.size += block.size;
    } else {
      runs.push({ kind: block.kind, name: block.name, size: block.size, count: 1, known: block.known, crcOk: block.crc_ok !== false });
    }
  }

  return (
    <section aria-label="File structure" className="mb-6">
      <h3 className="font-display text-lg font-bold">File structure</h3>
      <p className="mt-1 text-sm text-muted">
        The {structure.file_type} walked block by block, as a decoder reads it. Files can hide inside the image data,
        between blocks or after the end, where no viewer looks (the binwalk tool searches the same way).
      </p>

      {warnings.map((finding) => (
        <div
          key={finding.title}
          className={`mt-3 rounded-md border px-5 py-4 text-sm ${finding.severity === "high" ? "border-bad/40 bg-bad/5" : "border-warn/40 bg-warn/5"}`}
        >
          <p className={`font-semibold ${SEVERITY[finding.severity].text}`}>{finding.title}</p>
          <p className="mt-1 leading-relaxed text-ink">{finding.detail}</p>
        </div>
      ))}

      {structure.carved.length > 0 && (
        <ul className="mt-3 divide-y divide-line rounded-md border border-line text-sm">
          {structure.carved.map((file) => (
            <li key={file.offset} className="flex justify-between gap-4 px-4 py-2">
              <span className="font-semibold text-ink">{file.kind}</span>
              <span className="text-muted">
                {file.where} · byte {file.offset.toLocaleString()}
              </span>
            </li>
          ))}
        </ul>
      )}

      {pieces.length > 0 && (
        <>
          <h4 className="mt-4 text-sm font-semibold text-ink">What the hidden data is</h4>
          <p className="text-xs text-muted">
            Entropy runs from 0 to 8 bits per byte: text is about 4–5, encrypted or compressed data close to 8.
          </p>
          <ul className="mt-2 divide-y divide-line rounded-md border border-line text-sm">
            {pieces.map((piece, i) => (
              <li key={i} className="px-4 py-2.5">
                <p className="flex flex-wrap justify-between gap-x-4">
                  <span className="font-semibold text-ink">{piece.kind}</span>
                  <span className="text-xs text-muted">
                    {formatBytes(piece.size)} · entropy {piece.entropy.toFixed(1)}
                  </span>
                </p>
                <p className="text-xs text-muted">
                  {piece.source}
                  {piece.offset !== null ? ` · byte ${piece.offset.toLocaleString()}` : ""}
                </p>
                {/* Untrusted text from the file: React shows it as plain text, never as HTML. */}
                {piece.preview && (
                  <p className="mt-1 rounded-sm bg-paper px-2 py-1 font-mono text-xs text-ink [overflow-wrap:anywhere]">
                    {piece.preview}
                  </p>
                )}
              </li>
            ))}
          </ul>
        </>
      )}

      <ol className="mt-3 flex flex-wrap gap-1.5" aria-label={`${structure.blocks.length} blocks in file order`}>
        {runs.slice(0, MAX_CHIPS).map((run, i) => {
          const broken = !run.crcOk;
          const tone = broken
            ? "border-bad/50 bg-bad/5 text-bad"
            : !run.known
              ? "border-warn/50 bg-warn/5 text-warn"
              : "border-line bg-paper text-ink";
          const label = `${run.kind}${run.count > 1 ? ` ×${run.count}` : ""}`;
          const what = broken ? "wrong checksum" : !run.known ? run.name || "unknown" : run.name;
          return (
            <li
              key={i}
              title={`${label}${what ? ` (${what})` : ""}, ${formatBytes(run.size)}`}
              className={`rounded-sm border px-2 py-1 font-mono text-[11px] ${tone}`}
            >
              {label}
              {what && <span className="font-sans"> · {what}</span>}
              {(broken || !run.known) && <span aria-hidden> !</span>}
            </li>
          );
        })}
        {runs.length > MAX_CHIPS && <li className="px-2 py-1 text-xs text-muted">… {runs.length - MAX_CHIPS} more</li>}
      </ol>
      {structure.bytes_after_end > 0 && (
        <p className="mt-2 text-xs text-muted">
          Then {formatBytes(structure.bytes_after_end)} after the end of the image (see the box above).
        </p>
      )}
    </section>
  );
}
