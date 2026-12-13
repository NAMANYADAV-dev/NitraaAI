"use client";
/**
 * HowItWorks.tsx  -  the "How it works" section (navbar link: 02 How it works).
 *
 * WHAT IT DOES:
 *   An interactive walkthrough that follows ONE photo ("dog.jpg")
 *   through the four steps:
 *     LEFT   the four steps as a vertical timeline. Click a step (or use the
 *            arrow keys) to select it; the selected one opens to show its
 *            explanation.
 *     RIGHT  a big light table (the "stage") showing what happens to the
 *            photo at that step: dropped -> bytes checked -> scanned ->
 *            marked up with a verdict. Previous / Next buttons sit under it.
 *
 *   It uses the standard "tabs" pattern for accessibility: the steps are
 *   tabs (role="tab"), the stage is the tab panel (role="tabpanel"), and
 *   Up/Down/Home/End keys move between steps.
 *
 * AUTO-PLAY:
 *   The steps advance by themselves, 1 -> 2 -> 3 -> 4 -> 1 ..., every
 *   STEP_MS. A thin teal bar fills up under the current step; when it is
 *   full, the next step opens (we listen for the bar animation's end, so the
 *   bar and the switch always match). It PAUSES when:
 *     - the visitor presses the Pause button (Play resumes),
 *     - the mouse is over the walkthrough, or keyboard focus is inside it,
 *     - the section is scrolled off screen,
 *     - the visitor's system asks for reduced motion (then it never starts).
 *   Clicking a step jumps there and the timer starts again from that step.
 *   A pause button is required for accessibility (WCAG 2.2.2): anything that
 *   moves on its own for more than 5 seconds must be pausable.
 *
 *   Step 3's tool list ticks through the checks one by one.
 *
 * UNDER IT:
 *   BeyondTools.tsx: six animated cards on what NetraAI checks beyond the
 *   usual forensics tools.
 */

import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode } from "react";

/** How long each step stays open during auto-play, in milliseconds. */
const STEP_MS = 4500;

import DemoPhoto from "@/components/home/DemoPhoto";
import BeyondTools from "@/components/sections/BeyondTools";
import LightTable from "@/components/viewer/LightTable";
import { useReducedMotion } from "@/lib/use-reduced-motion";

/* ======================================================================== */
/* Small shared pieces                                                      */
/* ======================================================================== */

function CheckIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="M5 12.5l4.5 4.5L19 7.5" />
    </svg>
  );
}

/** Where the example "edited" spot is on the dog photo: the ball (% of the photo). */
const SPOT = { x: 54, y: 50 };

/** The example photo (DemoPhoto "dog") as a print lying on the table.
 *  `ring` draws the dashed saffron circle around the example edited spot. */
function Print({ ring = false, width = "w-56 sm:w-64", tilt = "-rotate-2", children }: {
  ring?: boolean;
  width?: string;
  tilt?: string;
  children?: ReactNode;
}) {
  return (
    <div className={`relative ${tilt} shrink-0 rounded-[3px] bg-surface p-2 pb-5 shadow-[0_1px_0_#dde2ec,0_16px_32px_-16px_rgb(14_22_48/0.4)]`}>
      <div className="relative overflow-hidden">
        <DemoPhoto name="dog" sizes="(min-width: 640px) 256px, 224px" className={width} />
        {ring && (
          <span
            className="absolute size-12 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-dashed border-tag"
            style={{ left: `${SPOT.x}%`, top: `${SPOT.y}%` }}
          />
        )}
        {children}
      </div>
    </div>
  );
}

/** A saffron evidence tag placed on a print (x, y in % of the photo). */
function Tag({ n, x, y }: { n: number; x: number; y: number }) {
  return (
    <span
      className="absolute grid size-6 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full bg-tag text-xs font-bold text-tag-ink ring-[3px] ring-tag/30"
      style={{ left: `${x}%`, top: `${y}%` }}
    >
      {n}
    </span>
  );
}

/* ======================================================================== */
/* The four stages                                                          */
/* ======================================================================== */

/** 1. The photo being dropped onto the table. */
function DropStage() {
  return (
    <div className="flex flex-col items-center gap-6">
      <div className="relative rounded-sm border-2 border-dashed border-iris/40 bg-iris-soft/40 px-10 py-8">
        <Print tilt="-rotate-6" />
        {/* the cursor that is dropping it */}
        <svg className="absolute -bottom-3 right-4 text-ink drop-shadow" width="26" height="26" viewBox="0 0 24 24" fill="currentColor" aria-hidden>
          <path d="M5 3l14 8-6 1.6L10 19z" stroke="#fff" strokeWidth="1.2" strokeLinejoin="round" />
        </svg>
      </div>
      <p className="rounded-full border border-line bg-surface px-3 py-1 text-xs font-medium">
        dog.jpg &middot; 3.1 MB
      </p>
    </div>
  );
}

/** 2. The first bytes of the file are read and the limits are checked. */
function SafetyStage() {
  const bytes = ["FF", "D8", "FF", "E0", "00", "10", "4A", "46", "49", "46", "00", "01"];
  return (
    <div className="flex w-full max-w-md flex-col gap-5">
      <div className="rounded-md border border-line bg-surface p-4">
        <p className="text-xs text-muted">First bytes of dog.jpg</p>
        {/* Monospace on purpose: these are raw bytes. The first three are
            the JPEG "signature", so they are highlighted. */}
        <p className="mt-2 flex flex-wrap gap-x-2 gap-y-1 font-mono text-sm">
          {bytes.map((b, i) => (
            <span key={i} className={i < 3 ? "rounded-[3px] bg-iris px-1 text-white" : "px-0.5 text-muted"}>
              {b}
            </span>
          ))}
        </p>
      </div>

      <ul className="space-y-2.5 text-sm">
        {["JPEG signature found", "3.1 MB, under the 25 MB limit", "12 megapixels, under the pixel limit"].map((line) => (
          <li key={line} className="flex items-center gap-2.5">
            <span className="grid size-5 place-items-center rounded-full bg-ok/10 text-ok">
              <CheckIcon />
            </span>
            {line}
          </li>
        ))}
      </ul>

      <p className="self-start rounded-full bg-ok px-3 py-1 text-xs font-semibold text-white">Safe to analyse</p>
    </div>
  );
}

/** How long each tool row in step 3 shows "Checking" before its result. */
const TOOL_TICK_MS = 520;

/** 3. The photo is scanned; the tools finish one by one (Waiting ->
 *  Checking -> result). With "reduce motion" all results show at once. */
function ToolsStage() {
  const tools = [
    { name: "Edits", status: "1 area found", tone: "text-bad", dot: "bg-bad" },
    { name: "Metadata", status: "Done", tone: "text-ok", dot: "bg-ok" },
    { name: "Malware", status: "Clean", tone: "text-ok", dot: "bg-ok" },
    { name: "Hidden data", status: "None", tone: "text-ok", dot: "bg-ok" },
    { name: "Device", status: "Updates ended", tone: "text-warn", dot: "bg-warn" },
    { name: "Location", status: "Address found", tone: "text-ok", dot: "bg-ok" },
  ];
  const reducedMotion = useReducedMotion();
  // How many rows have finished. The stage is rebuilt (key) each time the
  // step opens, so this always starts again from 0.
  const [done, setDone] = useState(0);
  useEffect(() => {
    if (reducedMotion) return;
    const timer = window.setInterval(() => {
      setDone((d) => {
        if (d + 1 >= tools.length) window.clearInterval(timer);
        return Math.min(d + 1, tools.length);
      });
    }, TOOL_TICK_MS);
    return () => window.clearInterval(timer);
  }, [reducedMotion, tools.length]);
  const finished = reducedMotion ? tools.length : done;
  return (
    <div className="flex w-full flex-col items-center gap-6 sm:flex-row sm:justify-center sm:gap-10">
      <Print ring>
        {/* "Heat" over the edited spot, like an error-level map. */}
        <span
          className="absolute size-20 -translate-x-1/2 -translate-y-1/2 rounded-full mix-blend-multiply"
          style={{
            left: `${SPOT.x}%`,
            top: `${SPOT.y}%`,
            background: "radial-gradient(circle, rgb(201 58 43 / 0.55), transparent 70%)",
          }}
        />
        {/* The scan line sweeps once each time this step is opened. */}
        <span className="scan-once pointer-events-none absolute inset-y-0 left-0 w-0.5 bg-iris shadow-[0_0_12px_2px_rgb(11_122_117/0.5)]" />
      </Print>

      <ul className="w-full max-w-[15rem] divide-y divide-line rounded-md border border-line bg-surface text-sm">
        {tools.map((tool, index) => {
          const state = index < finished ? "done" : index === finished ? "checking" : "waiting";
          return (
            <li key={tool.name} className="flex items-center justify-between gap-3 px-3.5 py-2">
              <span className="flex items-center gap-2 font-medium">
                <span
                  className={`size-2 rounded-full transition-colors duration-300 ${
                    state === "done" ? tool.dot : state === "checking" ? "animate-pulse bg-iris" : "bg-line"
                  }`}
                />
                <span className={state === "waiting" ? "text-muted" : ""}>{tool.name}</span>
              </span>
              {/* key=state replays the small fade each time the text changes */}
              <span
                key={state}
                className={`stage-in text-xs font-semibold ${
                  state === "done" ? tool.tone : state === "checking" ? "text-iris" : "text-muted"
                }`}
              >
                {state === "done" ? tool.status : state === "checking" ? "Checking" : "Waiting"}
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** 4. The marked-up photo with its verdict card. */
function VerdictStage() {
  const findings = [
    { title: "Edited area", level: "High", tone: "text-bad" },
    { title: "GPS doesn’t match", level: "Medium", tone: "text-warn" },
    { title: "Saved by an editor", level: "Low", tone: "text-ok" },
  ];
  return (
    <div className="flex w-full flex-col items-center gap-6 sm:flex-row sm:justify-center sm:gap-10">
      <Print ring>
        <Tag n={1} x={SPOT.x + 9} y={SPOT.y - 14} />
        <Tag n={2} x={84} y={24} />
        <Tag n={3} x={16} y={78} />
      </Print>

      <div className="w-full max-w-[15rem] rounded-md border border-line bg-surface p-4">
        <p className="mb-2 text-[11px] font-medium text-muted">Example result</p>
        <p className="font-display text-3xl font-extrabold leading-none tracking-tight text-warn">Suspicious</p>
        <div className="mt-3 flex items-center justify-between text-xs text-muted">
          <span>Risk score</span>
          <span className="font-semibold text-ink">62 / 100</span>
        </div>
        <div className="mt-1.5 h-1.5 rounded-full bg-line">
          <div className="h-full w-[62%] rounded-full bg-warn" />
        </div>
        <ol className="mt-4 space-y-2 text-xs">
          {findings.map((f, i) => (
            <li key={f.title} className="flex items-center gap-2">
              <span className="grid size-5 shrink-0 place-items-center rounded-full bg-tag text-[10px] font-bold text-tag-ink">
                {i + 1}
              </span>
              <span className="font-semibold text-ink">{f.title}</span>
              <span className={`ml-auto font-semibold ${f.tone}`}>{f.level}</span>
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}

/* ======================================================================== */
/* The steps                                                                */
/* ======================================================================== */

const STEPS: { title: string; text: string; stage: ReactNode }[] = [
  {
    title: "Drop an image",
    text: "Drag a photo onto the table or choose it from your device. JPEG, PNG, WebP, GIF, TIFF, BMP and HEIC (iPhone), up to 25 MB.",
    stage: <DropStage />,
  },
  {
    title: "Safety check",
    text: "NetraAI reads the file's first bytes to confirm it really is an image, not a program renamed to .jpg, and that it is not too large to open safely.",
    stage: <SafetyStage />,
  },
  {
    title: "Forensic checks",
    text: "More than 20 checks look for edited or copied areas, hidden data and malware, the phone and its security updates, and where the photo was taken.",
    stage: <ToolsStage />,
  },
  {
    title: "Read the verdict",
    text: "One verdict, a risk score from 0 to 100, and numbered findings that point to their exact spot on your image.",
    stage: <VerdictStage />,
  },
];

export default function HowItWorks() {
  const [active, setActive] = useState(0);
  // References to the four step buttons, so arrow keys can move focus.
  const tabRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const sectionRef = useRef<HTMLElement>(null);

  // ---- Auto-play state (see the AUTO-PLAY note at the top) ----------------
  const [playing, setPlaying] = useState(true); // the Pause / Play button
  const [hovering, setHovering] = useState(false); // mouse over the walkthrough
  const [keyboardInside, setKeyboardInside] = useState(false); // keyboard focus inside
  const [inView, setInView] = useState(false); // section visible on screen
  const reducedMotion = useReducedMotion(); // system "reduce motion" setting

  // Only play while at least 30% of the section is on screen, so visitors
  // arrive at step 1 instead of somewhere in the middle.
  useEffect(() => {
    const section = sectionRef.current;
    if (!section) return;
    const observer = new IntersectionObserver(([entry]) => setInView(entry.isIntersecting), { threshold: 0.3 });
    observer.observe(section);
    return () => observer.disconnect();
  }, []);

  const canAutoplay = !reducedMotion;
  const running = canAutoplay && playing && !hovering && !keyboardInside && inView;

  const select = (index: number, moveFocus = false) => {
    const next = (index + STEPS.length) % STEPS.length; // wrap around at the ends
    setActive(next);
    if (moveFocus) tabRefs.current[next]?.focus();
  };

  // Keyboard support for the step list (standard tabs behaviour).
  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    const keys: Record<string, number> = {
      ArrowDown: active + 1,
      ArrowRight: active + 1,
      ArrowUp: active - 1,
      ArrowLeft: active - 1,
      Home: 0,
      End: STEPS.length - 1,
    };
    if (event.key in keys) {
      event.preventDefault();
      select(keys[event.key], true);
    }
  };

  const step = STEPS[active];

  return (
    <section ref={sectionRef} id="how-it-works" className="border-t border-line py-20">
      {/* ---------- heading ---------- */}
      <div className="grid gap-4 lg:grid-cols-2 lg:items-end">
        <h2 className="font-display text-4xl font-extrabold tracking-[-0.03em] sm:text-5xl">How it works</h2>
        <p className="max-w-[44ch] text-lg leading-relaxed text-muted lg:justify-self-end">
          Follow one photo from upload to verdict. The steps play on their own; pick one to jump to it.
        </p>
      </div>

      <div
        className="mt-14 grid gap-10 lg:grid-cols-[minmax(0,0.85fr)_minmax(0,1.35fr)] lg:gap-14"
        // Pause while the visitor is pointing at it or moving through it with
        // the keyboard, so nothing changes under them.
        onMouseEnter={() => setHovering(true)}
        onMouseLeave={() => setHovering(false)}
        // :focus-visible is true for keyboard focus only, so a mouse click on
        // a step does NOT pause auto-play for good.
        onFocus={(event) => setKeyboardInside(event.target.matches(":focus-visible"))}
        onBlur={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setKeyboardInside(false);
        }}
      >
        {/* =============== LEFT: the steps (tabs) =============== */}
        <div role="tablist" aria-label="Steps" aria-orientation="vertical" className="flex flex-col self-start">
          {STEPS.map((s, index) => {
            const isActive = index === active;
            const isLast = index === STEPS.length - 1;
            return (
              <button
                key={s.title}
                ref={(el) => {
                  tabRefs.current[index] = el;
                }}
                type="button"
                role="tab"
                id={`hiw-tab-${index}`}
                aria-label={`Step ${index + 1}: ${s.title}`}
                aria-selected={isActive}
                aria-controls="hiw-panel"
                tabIndex={isActive ? 0 : -1} // only the active tab is in the Tab order
                onClick={() => select(index)}
                onKeyDown={onKeyDown}
                className={[
                  "group relative grid grid-cols-[2.5rem_1fr] gap-4 rounded-md py-4 pr-4 text-left transition-colors",
                  isActive ? "" : "hover:bg-surface/70",
                ].join(" ")}
              >
                {/* Timeline line: from under this circle down to the next
                    step's circle (none after the last step). Teal once the
                    reader has passed this step. */}
                {!isLast && (
                  <span
                    aria-hidden
                    className={`absolute -bottom-4 left-5 top-14 w-px ${index < active ? "bg-iris" : "bg-line"}`}
                  />
                )}
                <span
                  className={[
                    "relative z-10 grid size-10 place-items-center rounded-full font-display text-base font-bold ring-4 ring-paper transition-colors",
                    isActive
                      ? "bg-iris text-white"
                      : index < active
                        ? "border border-iris bg-iris-soft text-iris" // already passed
                        : "border border-line bg-surface text-muted group-hover:border-iris group-hover:text-iris",
                  ].join(" ")}
                >
                  {index + 1}
                </span>
                <span className="pt-1.5">
                  <span
                    className={[
                      "block font-display text-lg font-bold tracking-[-0.01em] transition-colors",
                      isActive ? "text-ink" : "text-muted group-hover:text-ink",
                    ].join(" ")}
                  >
                    {s.title}
                  </span>
                  {/* The explanation opens only for the selected step. The
                      panel repeats it for screen readers (sr-only), so here
                      it is hidden from them to avoid reading it twice. */}
                  {isActive && (
                    <span aria-hidden className="stage-in mt-1.5 block text-sm leading-relaxed text-muted">
                      {s.text}
                    </span>
                  )}

                  {/* Auto-play timer bar. It fills up over STEP_MS; when it
                      ends, the next step opens. key={active} restarts it on
                      every step change. Paused = the bar simply freezes. */}
                  {isActive && canAutoplay && (
                    <span aria-hidden className="mt-3 block h-0.5 overflow-hidden rounded-full bg-line">
                      <span
                        key={active}
                        className="step-progress block h-full rounded-full bg-iris"
                        style={
                          {
                            "--step-ms": `${STEP_MS}ms`,
                            animationPlayState: running ? "running" : "paused",
                          } as CSSProperties
                        }
                        onAnimationEnd={() => select(active + 1)}
                      />
                    </span>
                  )}
                </span>
              </button>
            );
          })}
        </div>

        {/* =============== RIGHT: the stage (tab panel) =============== */}
        <div role="tabpanel" id="hiw-panel" aria-labelledby={`hiw-tab-${active}`} className="min-w-0">
          <p className="sr-only">{step.text}</p>

          <LightTable>
            {/* key={active} rebuilds the stage on every change, which replays
                its fade-in (and step 3's scan line). */}
            <div key={active} className="stage-in flex min-h-[24rem] items-center justify-center p-6 sm:p-10">
              {step.stage}
            </div>
          </LightTable>

          {/* Step counter, Pause/Play, Previous / Next (they wrap around,
              like the auto-play loop). Handy on phones where the list is far above. */}
          <div className="mt-4 flex items-center justify-between gap-3">
            <p className="text-sm text-muted">
              Step <span className="font-semibold text-ink">{active + 1}</span> of {STEPS.length}
            </p>
            <div className="flex gap-2">
              {canAutoplay && (
                <button
                  type="button"
                  onClick={() => setPlaying((p) => !p)}
                  aria-label={playing ? "Pause the walkthrough" : "Play the walkthrough"}
                  className="inline-flex h-10 items-center gap-2 rounded-md border border-line bg-surface px-3 text-sm font-semibold text-ink transition-colors hover:border-iris hover:text-iris"
                >
                  {playing ? (
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden>
                      <rect x="6" y="5" width="4" height="14" rx="1" />
                      <rect x="14" y="5" width="4" height="14" rx="1" />
                    </svg>
                  ) : (
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden>
                      <path d="M7 4.5v15a1 1 0 0 0 1.5.86l12-7.5a1 1 0 0 0 0-1.72l-12-7.5A1 1 0 0 0 7 4.5Z" />
                    </svg>
                  )}
                  {playing ? "Pause" : "Play"}
                </button>
              )}
              <button
                type="button"
                onClick={() => select(active - 1)}
                aria-label="Previous step"
                className="grid size-10 place-items-center rounded-md border border-line bg-surface text-ink transition-colors hover:border-iris hover:text-iris"
              >
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                  <path d="M15 6l-6 6 6 6" />
                </svg>
              </button>
              <button
                type="button"
                onClick={() => select(active + 1)}
                aria-label="Next step"
                className="grid size-10 place-items-center rounded-md bg-iris text-white transition-colors hover:bg-iris/90"
              >
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                  <path d="M9 6l6 6-6 6" />
                </svg>
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* ---------- what NetraAI checks on top of the usual tools ---------- */}
      <BeyondTools />
    </section>
  );
}
