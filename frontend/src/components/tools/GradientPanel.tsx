/**
 * GradientPanel.tsx  -  the Gradient tab (Phase 3): a picture of which way
 * the light falls across the photo.
 *
 * WHAT IT DOES:
 *   The gradient picture is shown in the image area above, with the
 *   Original <-> Gradient slider (see ResultsView). This panel gives:
 *     1. A plain statement that this is a view to LOOK at, not a verdict.
 *     2. The colour wheel: which colour means which direction the light
 *        comes from. It is made with the SAME colour formula as the
 *        backend picture (hue from the direction, saturation 0.85), so the
 *        key matches the picture exactly. The centre fades to black, like
 *        flat parts of the picture.
 *     3. What to look for, step by step, and what fools the view.
 */

import type { AnalysisResult } from "@/types/api";

import { HowToRead, NotApplicable, Stat, ToolPanel } from "./PanelParts";

const INTRO =
  "Paints which way the light falls across the photo. Colour shows the direction brightness rises (towards the light), brightness shows how strong the change is. Objects lit by the same light share the same colours on their rounded edges.";

/** HSV -> "rgb(...)", the same maths as _hsv_to_rgb in luminance_gradient.py. */
function hsv(hue: number, saturation = 0.85, value = 1): string {
  const i = Math.floor(hue * 6) % 6;
  const f = hue * 6 - Math.floor(hue * 6);
  const p = value * (1 - saturation);
  const q = value * (1 - f * saturation);
  const t = value * (1 - (1 - f) * saturation);
  const [r, g, b] = [
    [value, t, p], [q, value, p], [p, value, t],
    [p, q, value], [t, p, value], [value, p, q],
  ][i];
  return `rgb(${Math.round(r * 255)} ${Math.round(g * 255)} ${Math.round(b * 255)})`;
}

/**
 * The wheel as a CSS conic gradient. CSS measures angles clockwise from the
 * TOP; the backend's hue counts counter-clockwise from the RIGHT
 * (0 = right, 0.25 = up). So the colour at CSS angle a is hue 0.25 - a/360.
 */
const WHEEL = `conic-gradient(${Array.from({ length: 37 }, (_, k) => {
  const angle = k * 10;
  return `${hsv((((0.25 - angle / 360) % 1) + 1) % 1)} ${angle}deg`;
}).join(", ")})`;

function ColourWheel() {
  const label = "absolute text-xs font-semibold text-ink";
  return (
    <figure className="flex shrink-0 flex-col items-center">
      <div className="relative size-44">
        <div
          role="img"
          aria-label="Colour wheel: red means brighter towards the right, yellow-green towards the top, cyan towards the left, violet towards the bottom. The darker the colour, the flatter the area."
          className="absolute inset-6 rounded-full"
          style={{ background: `radial-gradient(circle, rgb(0 0 0) 0%, rgb(0 0 0 / 0) 70%), ${WHEEL}` }}
        />
        <span className={`${label} left-1/2 top-0 -translate-x-1/2`}>Up</span>
        <span className={`${label} right-0 top-1/2 -translate-y-1/2`}>Right</span>
        <span className={`${label} bottom-0 left-1/2 -translate-x-1/2`}>Down</span>
        <span className={`${label} left-0 top-1/2 -translate-y-1/2`}>Left</span>
      </div>
      <figcaption className="mt-2 max-w-[13rem] text-center text-xs leading-relaxed text-muted">
        Colour = the side the light comes from. Dark centre = flat, no change.
      </figcaption>
    </figure>
  );
}

export default function GradientPanel({ result }: { result: AnalysisResult }) {
  const gradient = result.luminance_gradient;

  if (!gradient?.applicable) {
    return (
      <ToolPanel title="Gradient" intro={INTRO}>
        <NotApplicable reason="The image is too small or could not be read for the light direction view." />
      </ToolPanel>
    );
  }

  const flat = (gradient.full_strength ?? 0) < 1;

  return (
    <ToolPanel title="Gradient" intro={INTRO}>
      {/* ---- 1. What this is ---- */}
      <div className="rounded-md border border-line bg-paper px-5 py-4">
        <p className="font-display text-lg font-bold text-ink">
          {flat ? "The photo is almost flat" : "A view to look at, not a verdict"}
        </p>
        <p className="mt-1 text-sm leading-relaxed text-ink">
          {flat
            ? "There is very little change in brightness anywhere, so the gradient picture shows almost nothing."
            : "Working out the light direction automatically is not reliable, so this check never changes the result. Drag the slider above towards “Gradient” and compare the colours of objects that should share the same light."}
        </p>
      </div>

      {/* ---- 2. The key + what to look for ---- */}
      {/* Stacked: the panel column is narrow, and side by side squeezed the steps. */}
      <div className="mt-6 flex flex-col items-center gap-6">
        <ColourWheel />
        <div className="w-full min-w-0 text-sm leading-relaxed text-ink">
          <h3 className="font-display text-lg font-bold">What to look for</h3>
          <ol className="mt-2 list-decimal space-y-1.5 pl-5">
            <li>Find rounded things that should share one light: faces, arms, balls, bottles, car bodies.</li>
            <li>Note the colour on the side facing the light. Under one sun, it is about the same everywhere.</li>
            <li>
              An object whose colours point another way (for example red, light from the right, where everything else
              is cyan, light from the left) may have been pasted in from another photo.
            </li>
            <li>A smooth, dark patch inside a detailed area can mean it was smoothed over or painted.</li>
          </ol>
        </div>
      </div>

      {/* ---- 3. The numbers ---- */}
      <dl className="mt-6 grid grid-cols-2 gap-x-8 gap-y-4">
        <Stat
          label="Analysed size"
          value={`${gradient.analysed_width} × ${gradient.analysed_height}${gradient.downscaled ? " (scaled down)" : ""}`}
        />
        <Stat label="Full colour at" value={`${gradient.full_strength?.toFixed(1)} per px`} />
        <Stat label="In the score" value="No, view only" />
      </dl>

      <HowToRead>
        Several things change the colours without any editing: <strong className="text-ink">shadows</strong> (their
        edges point away from the light), <strong className="text-ink">reflections</strong> and shiny surfaces,{" "}
        <strong className="text-ink">more than one light</strong> (a window and a lamp), and{" "}
        <strong className="text-ink">patterns printed on things</strong> (stripes, text). Compare like with like:
        the lit side of one rounded object with the lit side of another. One odd colour alone proves nothing; use it
        together with the other tabs.
      </HowToRead>
    </ToolPanel>
  );
}
