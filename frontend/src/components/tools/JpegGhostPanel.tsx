/**
 * JpegGhostPanel.tsx  -  the JPEG ghosts tab (Phase 3): was some area saved
 * at a different JPEG quality before the rest?
 *
 * WHAT IT DOES:
 *   The ghost map is shown in the image area above, with the
 *   Original <-> Ghost map slider (see ResultsView). This panel gives:
 *     1. The answer in one box: area(s) with a different history, "saved as
 *        a JPEG before" (common and innocent), one history, or an honest
 *        "cannot check" (last save too low, too little detail).
 *     2. The numbers: last save, earlier save, share of the photo carrying
 *        it, the qualities tried.
 *     3. Each area with its marker number and what is different about it
 *        (it LACKS the photo's earlier ghost, or HAS its own).
 *     4. How to read the ghost map, and what the check cannot see.
 */

import { EvidenceTag } from "@/components/report/FindingsList";
import type { AnalysisResult } from "@/types/api";

import { HowToRead, NotApplicable, Stat, ToolPanel } from "./PanelParts";

const INTRO =
  "Re-saves the photo at many JPEG qualities. A part that was once saved at, say, quality 60 changes very little when saved at 60 again: that dip is its “ghost”. A pasted piece usually has a different saving history from the rest of the photo, so it stands out.";

const SAVED_BEFORE = "Photo was saved as a JPEG before";

export default function JpegGhostPanel({ result }: { result: AnalysisResult }) {
  const ghost = result.jpeg_ghost;

  if (!ghost?.applicable) {
    return (
      <ToolPanel title="JPEG ghosts" intro={INTRO}>
        <NotApplicable
          reason={
            result.jpeg_quality?.is_jpeg
              ? "The image is too small or could not be read for the JPEG ghost check."
              : `This is a ${result.file.format ?? "non-JPEG"} file, so it carries no JPEG saving history to read.`
          }
        />
      </ToolPanel>
    );
  }

  // Marker numbers = position of each area finding in the full findings list.
  // The backend writes one MEDIUM finding per area, in the same order as `areas`.
  const tagged = result.findings
    .map((finding, index) => ({ finding, number: index + 1 }))
    .filter(({ finding }) => finding.tool === "jpeg-ghost" && finding.evidence?.marker);
  const rows = ghost.areas.map((area, i) => ({ area, number: tagged[i]?.number }));
  // The tool's own summary: the last INFO finding that is not the "saved before" note.
  const summary = ghost.findings.filter((f) => f.severity === "info" && f.title !== SAVED_BEFORE).at(-1);
  const savedBefore = ghost.earlier_quality !== null;

  const answer =
    rows.length > 0
      ? {
          tone: "border-warn/40 bg-warn/5",
          colour: "text-warn",
          title: rows.length === 1 ? "One area has a different JPEG history" : `${rows.length} areas have a different JPEG history`,
          text: savedBefore
            ? `The photo was saved at about quality ${ghost.earlier_quality} before its last save, but the marked area was not: it was most likely pasted in afterwards. In the ghost map it stays light while the rest turns dark.`
            : "The marked area carries the ghost of an earlier save that the rest of the photo does not have: it was most likely pasted in from another JPEG. In the ghost map it is the dark patch.",
        }
      : savedBefore
        ? {
            tone: "border-line bg-paper",
            colour: "text-ink",
            title: `Saved as a JPEG before, at about quality ${ghost.earlier_quality}`,
            text: "The whole photo shares this earlier save, so every part has the same history. That is common and innocent: chat apps, websites and editors re-save photos.",
          }
        : summary?.title === "Every part has the same JPEG history"
          ? { tone: "border-ok/40 bg-ok/5", colour: "text-ok", title: summary.title, text: summary.detail }
          : { tone: "border-line bg-paper", colour: "text-ink", title: summary?.title ?? "No result", text: summary?.detail ?? "" };

  const tested = ghost.qualities_tested;

  return (
    <ToolPanel title="JPEG ghosts" intro={INTRO}>
      {/* ---- 1. The answer ---- */}
      <div className={`rounded-md border px-5 py-4 ${answer.tone}`}>
        <p className={`font-display text-lg font-bold ${answer.colour}`}>{answer.title}</p>
        <p className="mt-1 text-sm leading-relaxed text-ink">{answer.text}</p>
      </div>

      {/* ---- 2. The numbers ---- */}
      <dl className="mt-4 grid grid-cols-4 gap-x-8">
        <Stat label="Last saved at" value={ghost.last_quality ? `Quality ${ghost.last_quality}` : "n/a"} />
        <Stat label="Earlier save" value={savedBefore ? `Quality ~${ghost.earlier_quality}` : "None found"} />
        <Stat
          label="Share of photo"
          value={ghost.ghost_share === null ? "n/a" : `${(ghost.ghost_share * 100).toFixed(0)}%`}
        />
        <Stat
          label="Qualities tried"
          value={tested.length ? `${tested[0]}–${tested[tested.length - 1]}` : "n/a"}
        />
      </dl>

      {/* ---- 3. Each area ---- */}
      {rows.length > 0 && (
        <>
          <h3 className="mt-8 font-display text-lg font-bold">Areas with a different history</h3>
          <ul className="mt-3 divide-y divide-line border-y border-line">
            {rows.map(({ area, number }, i) => (
              <li key={i} className="flex items-center gap-4 py-3 text-sm">
                {number !== undefined && <EvidenceTag number={number} />}
                <span className="font-semibold text-ink">
                  {area.ghost_quality === null
                    ? `Lacks the photo’s ghost at quality ${ghost.earlier_quality}`
                    : `Has its own ghost at quality ${area.ghost_quality}`}
                </span>
                <span className="text-muted">covers {(area.area_share * 100).toFixed(1)}% of the photo</span>
                <span className="ml-auto text-xs font-semibold uppercase text-warn">medium</span>
              </li>
            ))}
          </ul>
        </>
      )}

      {ghost.cropped && (
        <p className="mt-4 text-sm text-muted">
          This photo is very large, so only its centre (12 megapixels) was checked.
        </p>
      )}

      <HowToRead>
        {ghost.map_quality !== null ? (
          <>
            The ghost map shows how much each part changed when re-saved at{" "}
            <strong className="text-ink">quality {ghost.map_quality}</strong>, compared with the other qualities.{" "}
            <strong className="text-ink">Dark</strong> means it changed very little: it was saved at about that
            quality before. Areas that disagree with their surroundings are the ones to look at. Flat parts (sky,
            walls) show as light because they carry no readable ghost.{" "}
          </>
        ) : (
          "No quality gave a clear ghost, so there is no ghost map. "
        )}
        A ghost only survives when the earlier save was at a <em>lower</em> quality than the last one, and a pasted
        piece only keeps it if it sits on the same 8&nbsp;&times;&nbsp;8 pixel grid as before. So &ldquo;same
        history&rdquo; is not proof that nothing was pasted.
      </HowToRead>
    </ToolPanel>
  );
}
