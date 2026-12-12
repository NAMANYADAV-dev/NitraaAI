/**
 * CopyMovePanel.tsx  -  the Copy-move tab (Phase 3): does a part of the
 * photo appear twice?
 *
 * WHAT IT DOES:
 *   The image area above shows the Original <-> Copies slider (see
 *   ResultsView): the "Copies" picture is the photo faded to grey with one
 *   copy in saffron and its twin in teal. Each clone's numbered tag sits on
 *   BOTH copies. This panel gives:
 *     1. The answer in one box: copied area(s) found, a repeating pattern
 *        that was set aside, or nothing copied.
 *     2. A colour key for the "Copies" picture (only when something was found).
 *     3. Each copied area: its tag, how far the twin is, how big it is, and
 *        how many matching blocks back it up.
 *     4. The numbers: blocks compared, analysed size.
 *     5. How to read it, including what the check cannot find (turned or
 *        resized copies).
 */

import { EvidenceTag } from "@/components/report/FindingsList";
import type { AnalysisResult } from "@/types/api";

import { HowToRead, NotApplicable, Stat, ToolPanel } from "./PanelParts";

const INTRO =
  "Looks for a part of the photo that was copied and pasted somewhere else in the same photo: a clone stamp over something to hide it, or a person, object or crowd doubled.";

/** "312 px right and 140 px down" - the direction from copy A to copy B. */
function describeShift(x: number, y: number): string {
  const parts = [];
  if (x !== 0) parts.push(`${Math.abs(x)} px ${x > 0 ? "right" : "left"}`);
  if (y !== 0) parts.push(`${Math.abs(y)} px ${y > 0 ? "down" : "up"}`);
  return parts.join(" and ") || "at the same place";
}

export default function CopyMovePanel({ result }: { result: AnalysisResult }) {
  const copyMove = result.copy_move;

  if (!copyMove?.applicable) {
    return (
      <ToolPanel title="Copy-move" intro={INTRO}>
        <NotApplicable reason="The image is too small or could not be read for the copy-move check." />
      </ToolPanel>
    );
  }

  // Marker numbers = position of each clone finding in the full findings list.
  // The backend writes one finding per clone (HIGH, or LOW for a drawn
  // graphic), in the same order as `clones`.
  const tagged = result.findings
    .map((finding, index) => ({ finding, number: index + 1 }))
    .filter(({ finding }) => finding.tool === "copy-move" && finding.evidence?.marker);
  const rows = copyMove.clones.map((clone, i) => ({ clone, number: tagged[i]?.number }));
  // The tool's own summary when nothing was copied.
  const summary = copyMove.findings.find((f) => f.severity === "info");

  // Every twin is in computer-drawn text or shapes: repeats by design.
  const onlyGraphic = rows.length > 0 && rows.every(({ clone }) => clone.graphic);

  const answer =
    onlyGraphic
      ? {
          tone: "border-warn/40 bg-warn/5",
          colour: "text-warn",
          title: rows.length === 1 ? "A shape repeats in a drawn graphic" : `${rows.length} shapes repeat in a drawn graphic`,
          text: "The twins sit in computer-drawn areas (text, a logo, icons or a screenshot), where letters and shapes repeat by design, so this is usually harmless. In a screenshot of a bill or a chat, check that a copied digit or word did not replace another one.",
        }
      : rows.length > 0
      ? {
          tone: "border-bad/40 bg-bad/5",
          colour: "text-bad",
          title: rows.length === 1 ? "One part of the photo appears twice" : `${rows.length} parts of the photo appear twice`,
          text: "Real scenes almost never repeat pixel for pixel, so one copy was most likely pasted over the other, often to hide or duplicate something. Drag the slider above towards \"Copies\" to see both coloured in.",
        }
      : copyMove.pattern_detected
        ? { tone: "border-line bg-paper", colour: "text-ink", title: summary?.title ?? "Repeating pattern", text: summary?.detail ?? "" }
        : { tone: "border-ok/40 bg-ok/5", colour: "text-ok", title: summary?.title ?? "No copied areas found", text: summary?.detail ?? "" };

  return (
    <ToolPanel title="Copy-move" intro={INTRO}>
      {/* ---- 1. The answer ---- */}
      <div className={`rounded-md border px-5 py-4 ${answer.tone}`}>
        <p className={`font-display text-lg font-bold ${answer.colour}`}>{answer.title}</p>
        <p className="mt-1 text-sm leading-relaxed text-ink">{answer.text}</p>
      </div>

      {/* ---- 2. Colour key for the "Copies" picture ---- */}
      {rows.length > 0 && (
        <ul className="mt-4 flex flex-wrap gap-x-6 gap-y-2 text-sm text-muted">
          <li className="flex items-center gap-2">
            <span aria-hidden className="size-3.5 rounded-sm bg-tag" />
            One copy (the upper one)
          </li>
          <li className="flex items-center gap-2">
            <span aria-hidden className="size-3.5 rounded-sm bg-iris" />
            Its twin
          </li>
          <li className="flex items-center gap-2">
            <EvidenceTag number={rows[0].number ?? 1} className="size-5 text-[10px]" />
            The same number sits on both copies
          </li>
        </ul>
      )}

      {/* ---- 3. Each copied area ---- */}
      {rows.length > 0 && (
        <>
          <h3 className="mt-8 font-display text-lg font-bold">Copied areas</h3>
          <ul className="mt-3 divide-y divide-line border-y border-line">
            {rows.map(({ clone, number }, i) => (
              <li key={i} className="flex items-center gap-4 py-3 text-sm">
                {number !== undefined && <EvidenceTag number={number} />}
                <span className="font-semibold text-ink">Twin {describeShift(clone.shift_x, clone.shift_y)}</span>
                <span className="text-muted">
                  each copy covers {(clone.area_share * 100).toFixed(1)}% of the photo ·{" "}
                  {clone.matches.toLocaleString()} matching blocks
                </span>
                <span className="ml-auto text-xs font-semibold uppercase text-bad">high</span>
              </li>
            ))}
          </ul>
        </>
      )}

      {/* ---- 4. The numbers ---- */}
      <dl className="mt-6 grid grid-cols-3 gap-x-8">
        <Stat label="Blocks compared" value={copyMove.blocks_compared.toLocaleString()} />
        <Stat label="Block size" value="16 × 16 px" />
        <Stat label="Analysed size" value={`${copyMove.analysed_width} × ${copyMove.analysed_height}`} />
      </dl>

      <HowToRead>
        The photo is cut into small overlapping blocks, and every block is compared with every other one. A real
        scene almost never repeats exactly, so <strong className="text-ink">hundreds of blocks that match with the
        same shift</strong>, all in one solid area, mean that area was copied. Regular patterns such as tiles, bricks
        or fences also repeat; they are recognised (each part matches many others, not just one twin) and set aside.
        The check finds copies that were moved, not ones that were turned or resized, and very small copies can be
        missed. So &ldquo;no copied areas&rdquo; is not proof that nothing was cloned.
      </HowToRead>
    </ToolPanel>
  );
}
