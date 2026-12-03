/**
 * JpegPanel.tsx  -  details of the JPEG quality estimate (the JPEG tab).
 *
 * WHAT IT DOES:
 *   Shows the estimated quality on a 0-100 bar, whether the compression
 *   tables are standard or custom, and both 8x8 tables as small grids:
 *   darker cell = bigger number = more detail thrown away there.
 */

import type { AnalysisResult } from "@/types/api";

import { HowToRead, NotApplicable, Stat, ToolPanel } from "./PanelParts";

/** An 8x8 table drawn as a grid; each cell's shade follows its value. */
function TableGrid({ title, values }: { title: string; values: number[] }) {
  const max = Math.max(...values, 1);
  return (
    <figure>
      <figcaption className="mb-2 text-sm font-semibold text-ink">{title}</figcaption>
      <div className="grid w-max grid-cols-8 gap-px overflow-hidden rounded-sm border border-line bg-line">
        {values.map((value, i) => (
          <span
            key={i}
            className="grid size-9 place-items-center font-mono text-[11px]"
            style={{
              // Higher value = darker teal, text flips to white when dark.
              backgroundColor: `rgb(11 122 117 / ${0.08 + (value / max) * 0.85})`,
              color: value / max > 0.5 ? "#fff" : "#0e1630",
            }}
          >
            {value}
          </span>
        ))}
      </div>
    </figure>
  );
}

export default function JpegPanel({ result }: { result: AnalysisResult }) {
  const jpeg = result.jpeg_quality;
  const intro =
    "Reads the compression tables stored inside the JPEG and works out which quality setting (1-100) the image was last saved at.";

  if (!jpeg?.is_jpeg || jpeg.estimated_quality === null) {
    return (
      <ToolPanel title="JPEG quality" intro={intro}>
        <NotApplicable reason={`This is a ${result.file.format ?? "non-JPEG"} file, so it has no JPEG compression tables.`} />
      </ToolPanel>
    );
  }

  const quality = jpeg.estimated_quality;
  return (
    <ToolPanel title="JPEG quality" intro={intro}>
      <div className="flex items-end gap-10">
        <div>
          <p className="font-display text-6xl font-extrabold leading-none tracking-tight">{quality}</p>
          <p className="mt-1 text-sm text-muted">estimated quality, out of 100</p>
        </div>
        <div className="flex-1 pb-2">
          <div
            role="meter"
            aria-label="Estimated JPEG quality"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={quality}
            className="h-2 rounded-full bg-line"
          >
            <div className={`h-full rounded-full ${quality <= 70 ? "bg-warn" : "bg-iris"}`} style={{ width: `${quality}%` }} />
          </div>
          <div className="mt-1.5 flex justify-between text-xs text-muted">
            <span>0 · smallest file</span>
            <span>100 · best quality</span>
          </div>
        </div>
      </div>

      <dl className="mt-6 grid grid-cols-3 gap-x-8">
        <Stat label="Tables" value={jpeg.standard_tables ? "Standard" : "Custom (camera or editor)"} />
        <Stat label="Number of tables" value={jpeg.table_count} />
        <Stat label="Strongly compressed" value={quality <= 70 ? "Yes" : "No"} />
      </dl>

      <div className="mt-8 flex flex-wrap gap-10">
        {jpeg.luminance_table && <TableGrid title="Brightness table" values={jpeg.luminance_table} />}
        {jpeg.chrominance_table && <TableGrid title="Colour table" values={jpeg.chrominance_table} />}
      </div>

      <HowToRead>
        Each number says how much detail is rounded off in one part of every 8×8 block: bigger numbers (darker
        cells) mean more detail thrown away. &ldquo;Custom&rdquo; tables come from a camera&rsquo;s own firmware or from
        editors such as Photoshop, so the quality shown is then only the nearest standard equivalent.
      </HowToRead>
    </ToolPanel>
  );
}
