"use client";
/**
 * ResultsView.tsx  -  the results screen ("case file") after an analysis.
 *
 * WHAT IT DOES (desktop / laptop layout):
 *
 *   ┌ case header: file name, size, verdict, risk score, Analyse another ┐
 *   │              Download report: [Include location] PDF  JSON          │
 *   ├ main tabs:  Overview | Camera & file | Edits | Hidden data | ...   ┤
 *   ├────────────────────────────────────────────────────────────────────┤
 *   │            the image (changes with the view) + its sliders          │
 *   │            the main tab's question                                  │
 *   │            buttons: Heatmap | ELA | Noise | ...                     │
 *   │            details of the selected view                             │
 *   │            findings of that view (Info notes folded)               │
 *   └────────────────────────────────────────────────────────────────────┘
 *
 *   ONE centred column, top to bottom (changed 2026-12-18): the buttons sit
 *   right under the image, so clicking "Noise" changes the picture just
 *   above it. The image is kept low enough that the buttons and the start
 *   of the details show without scrolling. Each view lists only ITS OWN
 *   findings, under its details: a list of every check's notes on top was
 *   confusing (e.g. "Colour components ready" on the Heatmap).
 *
 *   The six main tabs and their views come from lib/result-tabs.ts
 *   (GROUPS). Each main tab remembers the view you last opened in it.
 *   Every finding keeps ONE number everywhere (its place in the full list),
 *   so the tag on the image always matches the list. The full list is on
 *   the Overview; the other main tabs list only their own findings.
 *
 *   Image area per tab:
 *     Overview       original + every marker
 *     Location       original only (the place, address and on-click map are in its panel)
 *     Text           original + a box around each line of text read (the
 *                    line pointed at or clicked in the panel is highlighted)
 *     Web search     original only (clean copy + search sites in its panel)
 *     Thumbnail      Original <-> stored Preview slider (same shape only)
 *     Heatmap        Heatmap over the photo with an opacity slider; each
 *                    area outlined (the one pointed at in the panel is
 *                    highlighted)
 *     ELA            Original <-> ELA slider + ELA markers
 *     Noise          Original <-> Noise map slider + smooth-area markers
 *     Copy-move      Original <-> Copies slider + one tag on EACH copy
 *     JPEG ghosts    Original <-> Ghost map slider + area markers
 *     Histogram      original only (the evidence is the chart in its panel)
 *     Gradient       Original <-> Gradient slider (light direction view)
 *     PCA            Original <-> Component slider; the panel picks which of
 *                    the three components (opens on 2, where edits show best)
 *     Hidden pixels  Original <-> Revealed slider (when something is hidden)
 *     other tabs     original + that tool's markers
 *
 *   Both tab rows follow the standard "tabs" pattern: role="tab", arrow keys
 *   move between tabs, and only the selected tab is in the Tab order.
 *
 * Built for laptop and bigger screens first (phone layout comes later).
 */

import { useRef, useState, type KeyboardEvent } from "react";

import FindingsList from "@/components/report/FindingsList";
import CopyMovePanel from "@/components/tools/CopyMovePanel";
import DevicePanel from "@/components/tools/DevicePanel";
import ElaPanel from "@/components/tools/ElaPanel";
import JpegGhostPanel from "@/components/tools/JpegGhostPanel";
import GradientPanel from "@/components/tools/GradientPanel";
import HistogramPanel from "@/components/tools/HistogramPanel";
import HashesPanel from "@/components/tools/HashesPanel";
import HiddenPixelsPanel from "@/components/tools/HiddenPixelsPanel";
import StegoPanel from "@/components/tools/StegoPanel";
import JpegPanel from "@/components/tools/JpegPanel";
import LocationPanel from "@/components/tools/LocationPanel";
import ColoursPanel, { type StageCompare } from "@/components/tools/ColoursPanel";
import ComparePanel, { type CompareView } from "@/components/tools/ComparePanel";
import { useAnalysisStore } from "@/store/analysis-store";
import type { CompareResult, Finding } from "@/types/api";
import MetadataPanel from "@/components/tools/MetadataPanel";
import NoisePanel from "@/components/tools/NoisePanel";
import OverviewPanel from "@/components/tools/OverviewPanel";
import PcaPanel from "@/components/tools/PcaPanel";
import StringsPanel from "@/components/tools/StringsPanel";
import TextPanel from "@/components/tools/TextPanel";
import HeatmapPanel from "@/components/tools/HeatmapPanel";
import ThumbnailPanel from "@/components/tools/ThumbnailPanel";
import WebSearchPanel from "@/components/tools/WebSearchPanel";
import { formatBytes } from "@/lib/format";
import { getMarker, getOtherCopy } from "@/lib/markers";
import { GROUPS, groupOf, tabForTool, tabInfo, type GroupId, type TabId } from "@/lib/result-tabs";
import { SEVERITY, worstSeverity } from "@/lib/severity";
import { VERDICT } from "@/lib/verdict";
import type { AnalysisResult } from "@/types/api";

import ImageStage, { type StageBox, type StageMarker } from "./ImageStage";
import ReportActions from "./ReportActions";
import { ConfidenceBadge } from "./ScoreBreakdown";
import { DEFAULT_MAGNIFIER, type MagnifierSettings } from "@/components/viewer/Magnifier";

interface ResultsViewProps {
  result: AnalysisResult;
  /** The user's own image (a local blob: address). */
  previewUrl: string;
  onReset: () => void;
}

export default function ResultsView({ result, previewUrl, onReset }: ResultsViewProps) {
  const [active, setActive] = useState<TabId>("overview");
  // Magnifier on/off, zoom and contrast boost: kept here so they stay the
  // same when you switch tabs (the image stage is rebuilt per tab).
  const [magnifier, setMagnifier] = useState<MagnifierSettings>(DEFAULT_MAGNIFIER);
  // The Colours tab's current view (made in the browser by ColoursPanel).
  const [colourView, setColourView] = useState<StageCompare | null>(null);
  // The Hidden bits tab's viewer filter (made in the browser by StegoFiltersBox).
  const [stegoView, setStegoView] = useState<StageCompare | null>(null);
  // The Compare tab: the uploaded file, the answer and what to show above.
  const uploadedFile = useAnalysisStore((s) => s.file);
  const [comparison, setComparison] = useState<CompareResult | null>(null);
  const [compareView, setCompareView] = useState<CompareView>("difference");
  // PCA component on the slider. Kept here so the panel's buttons and the
  // slider stay in step. Opens on 2: edits show best there.
  const [pcaChoice, setPcaChoice] = useState(2);
  const pcaComponent = result.pca?.components.find((c) => c.number === pcaChoice) ?? result.pca?.components[1];
  // Text tab: the line clicked (kept) and the line pointed at (for now).
  const [textPinned, setTextPinned] = useState<number | null>(null);
  const [textPointed, setTextPointed] = useState<number | null>(null);
  // Heatmap tab: the area pointed at in the panel (its outline is highlighted).
  const [heatPointed, setHeatPointed] = useState<number | null>(null);
  // The view each main tab showed last, so going back opens it again.
  const [lastView, setLastView] = useState<Partial<Record<GroupId, TabId>>>({});
  const groupRefs = useRef<Partial<Record<GroupId, HTMLButtonElement | null>>>({});
  const viewRefs = useRef<Partial<Record<TabId, HTMLButtonElement | null>>>({});
  const activeTab = tabInfo(active);
  const activeGroup = groupOf(active);
  const verdict = VERDICT[result.verdict];

  // ---- Selecting a view or a main tab ----------------------------------------
  const select = (id: TabId) => {
    setActive(id);
    setLastView((now) => ({ ...now, [groupOf(id).id]: id }));
  };
  const selectGroup = (id: GroupId, moveFocus = false) => {
    const group = GROUPS.find((g) => g.id === id) ?? GROUPS[0];
    select(lastView[id] ?? group.tabs[0]);
    if (moveFocus) groupRefs.current[id]?.focus();
  };

  /** Arrow keys, Home and End within a tab row (standard tabs behaviour). */
  const step = (event: KeyboardEvent<HTMLButtonElement>, index: number, count: number): number | null => {
    const target =
      event.key === "ArrowRight" ? index + 1
        : event.key === "ArrowLeft" ? index - 1
          : event.key === "Home" ? 0
            : event.key === "End" ? count - 1
              : null;
    if (target === null) return null;
    event.preventDefault();
    return (target + count) % count;
  };
  const onGroupKey = (event: KeyboardEvent<HTMLButtonElement>) => {
    const next = step(event, GROUPS.findIndex((g) => g.id === activeGroup.id), GROUPS.length);
    if (next !== null) selectGroup(GROUPS[next].id, true);
  };
  const onViewKey = (event: KeyboardEvent<HTMLButtonElement>) => {
    const views = activeGroup.tabs;
    const next = step(event, views.indexOf(active), views.length);
    if (next === null) return;
    select(views[next]);
    viewRefs.current[views[next]]?.focus();
  };

  // ---- Findings: one number each, and which main tab / view they belong to --
  const numberOf = (finding: Finding) => result.findings.indexOf(finding) + 1;
  const findingsOfGroup = (id: GroupId) => result.findings.filter((f) => groupOf(tabForTool(f.tool)).id === id);
  const findingsOfView = (id: TabId) => result.findings.filter((f) => tabForTool(f.tool) === id);
  // This view's own findings: real ones open, Info notes folded away.
  const viewFindings = active === "overview" ? [] : findingsOfView(active);
  const viewEvidence = viewFindings.filter((f) => f.severity !== "info");
  const viewNotes = viewFindings.filter((f) => f.severity === "info");

  // ---- Markers for the image area ------------------------------------------
  // A marker's number = its finding's position in the full findings list,
  // so it matches the number in the findings column.
  // A copy-move finding also tags the twin copy, with the same number.
  const markers: StageMarker[] = result.findings.flatMap((finding, index) => {
    const belongsHere = active === "overview" || finding.tool === activeTab.tool;
    if (!belongsHere) return [];
    return [getMarker(finding), getOtherCopy(finding)].flatMap((point) =>
      point ? [{ number: index + 1, ...point }] : [],
    );
  });

  // Boxes around the lines of text, on the Text tab only.
  const highlighted = textPointed ?? textPinned;
  const boxes: StageBox[] =
    active === "text" && result.ocr?.status === "found"
      ? result.ocr.lines.map((line, index) => ({
          key: `ocr-${index}`,
          x: line.box[0],
          y: line.box[1],
          w: line.box[2],
          h: line.box[3],
          active: highlighted === index,
        }))
      : active === "heatmap" && result.heatmap?.applicable
        ? // The heatmap's areas, outlined on the photo.
          result.heatmap.regions.map((region, index) => ({
            key: `heat-${index}`,
            x: region.left,
            y: region.top,
            w: region.width,
            h: region.height,
            active: heatPointed === index,
          }))
        : active === "compare" && comparison
        ? // The changed areas found by the Compare tab.
          comparison.areas.map((area, index) => ({ key: `change-${index}`, ...area }))
        : [];

  // Second image for the compare slider, when the tab has one.
  const thumb = result.thumbnail;
  const compareFor: Partial<Record<TabId, { src: string; label: string; alt: string } | null>> = {
    ela: result.ela?.image ? { src: result.ela.image, label: "ELA", alt: "Error level analysis of the image" } : null,
    noise: result.noise?.image
      ? { src: result.noise.image, label: "Noise map", alt: "Noise map: bright squares have more sensor grain" }
      : null,
    copymove: result.copy_move?.image
      ? { src: result.copy_move.image, label: "Copies", alt: "The photo faded to grey, one copy in saffron and its twin in teal" }
      : null,
    // Not for a cropped (very big) photo: the map would not line up.
    ghosts:
      result.jpeg_ghost?.image && !result.jpeg_ghost.cropped
        ? {
            src: result.jpeg_ghost.image,
            label: "Ghost map",
            alt: `Ghost map at quality ${result.jpeg_ghost.map_quality}: dark parts were saved at about that quality before`,
          }
        : null,
    gradient: result.luminance_gradient?.image
      ? {
          src: result.luminance_gradient.image,
          label: "Gradient",
          alt: "Light direction view: colour shows which way brightness rises, brightness how strongly",
        }
      : null,
    pca: pcaComponent?.image
      ? {
          src: pcaComponent.image,
          label: `Component ${pcaComponent.number}`,
          alt: `Colour component ${pcaComponent.number}: mid-grey is the photo's average colour`,
        }
      : null,
    // Only when both have the same shape, so the wipe lines up.
    thumbnail:
      thumb?.image && thumb.aspect_matches && !thumb.letterboxed
        ? { src: thumb.image, label: "Preview", alt: "The preview stored inside the photo, enlarged" }
        : null,
    // The chosen viewer filter; until it is ready, the server's lowest bit
    // of the first colour, wiped against the photo.
    stego: stegoView ?? (result.stego?.planes[0]
      ? {
          src: result.stego.planes[0].image,
          label: "Lowest bit",
          alt: `${result.stego.planes[0].channel} bit 0 of every pixel: white = 1, black = 0`,
        }
      : null),
    colours: colourView,
    compare: !comparison?.second_image
      ? null
      : compareView === "difference" && comparison.difference_image
        ? {
            src: comparison.difference_image,
            label: "Differences",
            alt: "This image faded to grey, with the parts that differ from the second image in saffron",
          }
        : { src: comparison.second_image, label: "Second image", alt: "The second image, scaled to this one's size" },
    hidden: result.hidden_pixels?.pixel_map
      ? {
          src: result.hidden_pixels.pixel_map,
          label: "Hidden view",
          alt: "Hidden-pixel view: visible pixels faded, invisible pixels in full colour",
        }
      : null,
  };
  const compare = compareFor[active] ?? undefined;
  // The heatmap is laid OVER the photo (see-through), not wiped against it.
  const overlay =
    active === "heatmap" && result.heatmap?.image
      ? {
          src: result.heatmap.image,
          label: "Heatmap",
          alt: "Heatmap over the photo: clear where calm, yellow to red where the edit checks point",
        }
      : undefined;

  // ---- The selected tab's details ------------------------------------------
  const panel = {
    overview: (
      <OverviewPanel
        result={result}
        meaning={result.verdict_summary ?? verdict.meaning}
        numberOf={numberOf}
        onOpen={(id) => select(id)}
        onFinding={(finding) => select(tabForTool(finding.tool))}
      />
    ),
    metadata: result.metadata ? <MetadataPanel metadata={result.metadata} device={result.device} service={result.service} c2pa={result.c2pa} /> : null,
    device: <DevicePanel result={result} />,
    location: <LocationPanel result={result} />,
    text: <TextPanel result={result} pinned={textPinned} onPin={setTextPinned} onPoint={setTextPointed} />,
    search: <WebSearchPanel result={result} previewUrl={previewUrl} />,
    thumbnail: <ThumbnailPanel result={result} previewUrl={previewUrl} />,
    heatmap: <HeatmapPanel result={result} pointed={heatPointed} onPoint={setHeatPointed} onOpen={select} />,
    ela: <ElaPanel result={result} />,
    noise: <NoisePanel result={result} />,
    copymove: <CopyMovePanel result={result} />,
    jpeg: <JpegPanel result={result} />,
    ghosts: <JpegGhostPanel result={result} />,
    histogram: <HistogramPanel result={result} />,
    colours: <ColoursPanel previewUrl={previewUrl} onCompare={setColourView} />,
    compare: (
      <ComparePanel
        file={uploadedFile}
        result={comparison}
        onResult={setComparison}
        view={compareView}
        onView={setCompareView}
      />
    ),
    gradient: <GradientPanel result={result} />,
    pca: <PcaPanel result={result} chosen={pcaComponent?.number ?? 2} onChoose={setPcaChoice} />,
    strings: <StringsPanel result={result} />,
    hidden: <HiddenPixelsPanel result={result} />,
    stego: <StegoPanel result={result} file={uploadedFile} onCompare={setStegoView} />,
    hashes: <HashesPanel result={result} />,
  }[active];

  return (
    <div className="pb-20">
      {/* =============== Case header =============== */}
      <header className="flex items-end justify-between gap-8 pb-6 pt-8">
        <div className="min-w-0">
          {/* React escapes all text, so even a strange filename can never run as code. */}
          <h1 className="truncate font-display text-3xl font-extrabold tracking-[-0.02em]">{result.file.filename}</h1>
          <p className="mt-1 text-sm text-muted">
            {result.file.width && result.file.height ? `${result.file.width} × ${result.file.height} px · ` : ""}
            {formatBytes(result.file.size_bytes)} · {result.file.mime_type}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-8">
          <div className="text-right">
            <p className={`font-display text-2xl font-extrabold leading-none tracking-tight ${verdict.colour}`}>
              {verdict.label}
            </p>
            <p className="mt-1 text-sm text-muted">
              Risk score <span className="font-semibold text-ink">{result.risk_score}</span> / 100
            </p>
            {/* How far to trust it (score engine). Older servers send none. */}
            {result.score_breakdown && (
              <p className="mt-0.5 text-xs">
                <ConfidenceBadge level={result.score_breakdown.confidence_level} />
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onReset}
            className="rounded-md bg-iris px-5 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-iris/90"
          >
            Analyse another image
          </button>
        </div>
      </header>

      {/* =============== Download report (PDF / JSON, made in the browser) =============== */}
      <div className="pb-4">
        <ReportActions result={result} photoSrc={result.preview ?? previewUrl} />
      </div>

      {/* =============== Main tabs (sticky under the navbar) =============== */}
      <div className="sticky top-16 z-10 -mx-6 border-y border-line bg-paper/90 px-6 backdrop-blur">
        <div role="tablist" aria-label="Analysis" className="flex gap-1 overflow-x-auto overflow-y-hidden">
          {GROUPS.map((group) => {
            const isActive = group.id === activeGroup.id;
            const worst = worstSeverity(group.id === "overview" ? [] : findingsOfGroup(group.id));
            return (
              <button
                key={group.id}
                ref={(el) => {
                  groupRefs.current[group.id] = el;
                }}
                type="button"
                role="tab"
                id={`result-tab-${group.id}`}
                aria-selected={isActive}
                aria-controls="result-panel"
                tabIndex={isActive ? 0 : -1}
                onClick={() => selectGroup(group.id)}
                onKeyDown={onGroupKey}
                className={[
                  "relative flex items-center gap-2 whitespace-nowrap px-4 py-3.5 font-display text-[15px] font-semibold transition-colors",
                  isActive ? "text-ink" : "text-muted hover:text-ink",
                ].join(" ")}
              >
                {group.label}
                {/* Dot = the most serious finding in this main tab (info gets none). */}
                {worst && worst !== "info" && (
                  <>
                    <span aria-hidden className={`size-2 rounded-full ${SEVERITY[worst].dot}`} />
                    <span className="sr-only">({SEVERITY[worst].label} finding)</span>
                  </>
                )}
                <span
                  aria-hidden
                  className={`absolute inset-x-3 bottom-0 h-0.5 rounded-full bg-iris transition-opacity ${isActive ? "opacity-100" : "opacity-0"}`}
                />
              </button>
            );
          })}
        </div>
      </div>

      {/* =============== One column: image -> buttons -> details =============== */}
      <div className="mx-auto mt-8 max-w-4xl">
        <ImageStage
          // key: start every compare slider in the middle again
          key={active}
          src={previewUrl}
          alt="The image you uploaded"
          markers={markers}
          compare={compare}
          overlay={overlay}
          boxes={boxes}
          magnifier={magnifier}
          onMagnifierChange={(change) => setMagnifier((now) => ({ ...now, ...change }))}
        />

        <div role="tabpanel" id="result-panel" aria-labelledby={`result-tab-${activeGroup.id}`} className="mt-8 min-w-0 space-y-6">
          {/* The main tab's question and its views, right under the image. */}
          {activeGroup.tabs.length > 1 && (
            <div className="border-t border-line pt-6">
              <p className="font-display text-sm font-semibold uppercase tracking-[0.12em] text-iris">{activeGroup.label}</p>
              <p className="mt-1 font-display text-xl font-bold tracking-[-0.01em] text-ink">{activeGroup.question}</p>
              <div role="tablist" aria-label={`${activeGroup.label} checks`} className="mt-3 flex flex-wrap gap-2">
                {activeGroup.tabs.map((id) => {
                  const view = tabInfo(id);
                  const isActive = id === active;
                  const worst = worstSeverity(findingsOfView(id));
                  const notApplicable = view.notApplicable?.(result) ?? null;
                  return (
                    <button
                      key={id}
                      ref={(el) => {
                        viewRefs.current[id] = el;
                      }}
                      type="button"
                      role="tab"
                      aria-selected={isActive}
                      aria-controls="result-view"
                      tabIndex={isActive ? 0 : -1}
                      onClick={() => select(id)}
                      onKeyDown={onViewKey}
                      title={notApplicable ?? undefined}
                      className={[
                        "inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-sm font-semibold transition-colors",
                        isActive
                          ? "bg-iris text-white"
                          : notApplicable
                            ? "bg-surface text-muted/60 ring-1 ring-line hover:text-muted"
                            : "bg-surface text-muted ring-1 ring-line hover:text-ink hover:ring-iris/40",
                      ].join(" ")}
                    >
                      {view.label}
                      {worst && worst !== "info" && (
                        <>
                          <span aria-hidden className={`size-1.5 rounded-full ${isActive ? "bg-white" : SEVERITY[worst].dot}`} />
                          <span className="sr-only">({SEVERITY[worst].label} finding)</span>
                        </>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          <div id="result-view">{panel}</div>

          {/* This view's own findings, after its details. Info notes are
              folded: they say "nothing here" or "view ready", not evidence. */}
          {viewFindings.length > 0 && (
            <section aria-label={`Findings from ${activeTab.label}`} className="rounded-md border border-line bg-surface px-4 pt-3">
              <h2 className="flex items-baseline justify-between pb-2 font-display text-[15px] font-bold">
                Findings from {activeTab.label}
                <span className="text-sm font-normal text-muted">{viewFindings.length}</span>
              </h2>
              {viewEvidence.length > 0 && (
                <FindingsList compact findings={viewEvidence} numberOf={numberOf} onSelect={(finding) => select(tabForTool(finding.tool))} />
              )}
              {viewNotes.length > 0 && (
                <details className="group border-t border-line py-3 text-sm">
                  <summary className="cursor-pointer select-none font-semibold text-muted hover:text-ink">
                    {viewEvidence.length > 0 ? "Notes" : "Nothing suspicious, only notes"} ({viewNotes.length})
                  </summary>
                  <div className="mt-2">
                    <FindingsList compact findings={viewNotes} numberOf={numberOf} onSelect={(finding) => select(tabForTool(finding.tool))} />
                  </div>
                </details>
              )}
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
