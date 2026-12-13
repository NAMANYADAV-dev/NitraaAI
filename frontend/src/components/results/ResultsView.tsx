"use client";
/**
 * ResultsView.tsx  -  the results screen ("case file") after an analysis.
 *
 * WHAT IT DOES (desktop / laptop layout):
 *
 *   ┌ case header: file name, size, verdict, risk score, Analyse another ┐
 *   ├ sub-navbar:  Overview | Metadata | ELA | JPEG | Strings | ... (sticky)┤
 *   ├──────────────────────────────────────┬─────────────────────────────┤
 *   │ image area (changes with the tab)    │ all findings (always shown, │
 *   │ details of the selected tab          │ click one = open its tab)   │
 *   └──────────────────────────────────────┴─────────────────────────────┘
 *
 *   Image area per tab:
 *     Overview       original + every marker
 *     Location       original only (the place, address and on-click map are in its panel)
 *     Text           original + a box around each line of text read (the
 *                    line pointed at or clicked in the panel is highlighted)
 *     Web search     original only (clean copy + search sites in its panel)
 *     Thumbnail      Original <-> stored Preview slider (same shape only)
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
 *   The tab bar follows the standard "tabs" pattern: role="tab", arrow keys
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
import type { CompareResult } from "@/types/api";
import MetadataPanel from "@/components/tools/MetadataPanel";
import NoisePanel from "@/components/tools/NoisePanel";
import OverviewPanel from "@/components/tools/OverviewPanel";
import PcaPanel from "@/components/tools/PcaPanel";
import StringsPanel from "@/components/tools/StringsPanel";
import TextPanel from "@/components/tools/TextPanel";
import ThumbnailPanel from "@/components/tools/ThumbnailPanel";
import WebSearchPanel from "@/components/tools/WebSearchPanel";
import { formatBytes } from "@/lib/format";
import { getMarker, getOtherCopy } from "@/lib/markers";
import { TABS, tabForTool, type TabId } from "@/lib/result-tabs";
import { SEVERITY, worstSeverity } from "@/lib/severity";
import { VERDICT } from "@/lib/verdict";
import type { AnalysisResult } from "@/types/api";

import ImageStage, { type StageBox, type StageMarker } from "./ImageStage";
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
  const tabRefs = useRef<Partial<Record<TabId, HTMLButtonElement | null>>>({});
  const activeTab = TABS.find((tab) => tab.id === active) ?? TABS[0];
  const verdict = VERDICT[result.verdict];

  // ---- Tabs: select, and arrow-key support ---------------------------------
  const select = (id: TabId, moveFocus = false) => {
    setActive(id);
    if (moveFocus) tabRefs.current[id]?.focus();
  };
  const onTabKey = (event: KeyboardEvent<HTMLButtonElement>) => {
    const index = TABS.findIndex((tab) => tab.id === active);
    const target =
      event.key === "ArrowRight" ? index + 1
        : event.key === "ArrowLeft" ? index - 1
          : event.key === "Home" ? 0
            : event.key === "End" ? TABS.length - 1
              : null;
    if (target === null) return;
    event.preventDefault();
    select(TABS[(target + TABS.length) % TABS.length].id, true);
  };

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
    // The lowest bit of the first colour, wiped against the photo.
    stego: result.stego?.planes[0]
      ? {
          src: result.stego.planes[0].image,
          label: "Lowest bit",
          alt: `${result.stego.planes[0].channel} bit 0 of every pixel: white = 1, black = 0`,
        }
      : null,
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

  // ---- The selected tab's details ------------------------------------------
  const panel = {
    overview: <OverviewPanel result={result} onOpen={(id) => select(id)} />,
    metadata: result.metadata ? <MetadataPanel metadata={result.metadata} device={result.device} service={result.service} c2pa={result.c2pa} /> : null,
    device: <DevicePanel result={result} />,
    location: <LocationPanel result={result} />,
    text: <TextPanel result={result} pinned={textPinned} onPin={setTextPinned} onPoint={setTextPointed} />,
    search: <WebSearchPanel result={result} previewUrl={previewUrl} />,
    thumbnail: <ThumbnailPanel result={result} previewUrl={previewUrl} />,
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
    stego: <StegoPanel result={result} />,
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

      {/* =============== Sub-navbar: the tool tabs (sticky under the navbar) =============== */}
      <div className="sticky top-16 z-10 -mx-6 border-y border-line bg-paper/90 px-6 backdrop-blur">
        <div role="tablist" aria-label="Analysis tools" className="flex gap-1 overflow-x-auto overflow-y-hidden">
          {TABS.map((tab) => {
            const isActive = tab.id === active;
            const findings = tab.tool ? result.findings.filter((f) => f.tool === tab.tool) : [];
            const worst = worstSeverity(findings);
            const notApplicable = tab.notApplicable?.(result) ?? null;
            return (
              <button
                key={tab.id}
                ref={(el) => {
                  tabRefs.current[tab.id] = el;
                }}
                type="button"
                role="tab"
                id={`result-tab-${tab.id}`}
                aria-selected={isActive}
                aria-controls="result-panel"
                tabIndex={isActive ? 0 : -1}
                onClick={() => select(tab.id)}
                onKeyDown={onTabKey}
                className={[
                  "relative flex items-center gap-2 whitespace-nowrap px-4 py-3.5 font-display text-[15px] font-semibold transition-colors",
                  isActive ? "text-ink" : notApplicable ? "text-muted/60 hover:text-muted" : "text-muted hover:text-ink",
                ].join(" ")}
              >
                {tab.label}
                {/* Dot = the most serious finding in this tab (info gets none). */}
                {worst && worst !== "info" && (
                  <>
                    <span aria-hidden className={`size-2 rounded-full ${SEVERITY[worst].dot}`} />
                    <span className="sr-only">({SEVERITY[worst].label} finding)</span>
                  </>
                )}
                <span
                  aria-hidden
                  className={`absolute inset-x-3 bottom-0 h-0.5 rounded-full bg-iris ${isActive ? "opacity-100" : "opacity-0"}`}
                />
              </button>
            );
          })}
        </div>
      </div>

      {/* =============== Main area + findings column =============== */}
      <div className="mt-8 grid grid-cols-[minmax(0,1fr)_22rem] gap-10">
        <div role="tabpanel" id="result-panel" aria-labelledby={`result-tab-${active}`} className="min-w-0 space-y-8">
          <ImageStage
            // key: start every compare slider in the middle again
            key={active}
            src={previewUrl}
            alt="The image you uploaded"
            markers={markers}
            compare={compare}
            boxes={boxes}
            magnifier={magnifier}
            onMagnifierChange={(change) => setMagnifier((now) => ({ ...now, ...change }))}
          />
          {panel}
        </div>

        <aside aria-label="All findings" className="sticky top-36 self-start">
          <div className="flex items-baseline justify-between">
            <h2 className="font-display text-lg font-bold">All findings</h2>
            <span className="text-sm text-muted">{result.findings.length}</span>
          </div>
          {/* The scoring engine's own sentence, else the generic meaning. */}
          <p className="mt-1 text-sm text-muted">{result.verdict_summary ?? verdict.meaning}</p>
          {/* What decided the verdict: the strongest findings, by title. */}
          {result.verdict_reasons?.length > 0 && (
            <div className="mt-3 rounded-sm border border-line bg-paper px-3.5 py-2.5 text-sm">
              <p className="font-semibold text-ink">Decided by</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-4 text-muted">
                {result.verdict_reasons.map((reason) => (
                  <li key={reason}>{reason}</li>
                ))}
              </ul>
            </div>
          )}
          <div className="mt-4 max-h-[calc(100vh-14rem)] overflow-y-auto pr-1">
            <FindingsList compact findings={result.findings} onSelect={(finding) => select(tabForTool(finding.tool))} />
          </div>
        </aside>
      </div>
    </div>
  );
}
