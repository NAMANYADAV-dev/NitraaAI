/**
 * colour-views.ts  -  the Colours tab's pictures, made in the browser.
 *
 * WHAT IT DOES:
 *   Splits the photo into views that show what the eye misses:
 *     sweep        level sweep: a steep contrast curve around one brightness
 *                  level. Slide the level from dark to light and each band
 *                  of brightness gets full detail in turn. A pasted part
 *                  often "pops" at a different level than its surroundings.
 *     red / green / blue   one colour on its own, as grey. An edit or a paste
 *                  can show in one colour and hide in the others.
 *     hue          the colour tone only, at full strength and brightness.
 *     saturation   how strong the colour is, as grey. Retouched skin and
 *                  recoloured objects often stand out here.
 *     value        the brightness of the strongest colour, as grey.
 *
 * HOW: the photo is read once into arrays (`readPixels`), then each view is
 * a quick loop over them (`renderView`) and becomes a PNG for the image
 * stage, where it can be wiped against the photo and magnified. Nothing is
 * sent anywhere. Very large photos are read at most MAX_SIDE pixels wide or
 * high, so the slider stays smooth.
 */

export type ColourView = "sweep" | "red" | "green" | "blue" | "hue" | "saturation" | "value";

export const MAX_SIDE = 2000;

export interface PixelArrays {
  width: number;
  height: number;
  /** True when the photo was read smaller than it is. */
  reduced: boolean;
  r: Uint8Array;
  g: Uint8Array;
  b: Uint8Array;
  /** Brightness as people see it (Rec. 601), 0-255. */
  luma: Uint8Array;
  /** Hue 0-359, saturation and value 0-255 (HSV). */
  h: Uint16Array;
  s: Uint8Array;
  v: Uint8Array;
}

export interface SweepSettings {
  /** The brightness level in the middle of the band, 0-255. */
  level: number;
  /** How wide the band with full detail is, in brightness steps. */
  width: number;
}

function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error("The image could not be read."));
    image.src = src;
  });
}

/** Read the photo once into per-pixel arrays. */
export async function readPixels(src: string): Promise<PixelArrays> {
  const image = await loadImage(src);
  const scale = Math.min(1, MAX_SIDE / Math.max(image.naturalWidth, image.naturalHeight));
  const width = Math.max(1, Math.round(image.naturalWidth * scale));
  const height = Math.max(1, Math.round(image.naturalHeight * scale));

  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) throw new Error("This browser cannot draw the image.");
  ctx.drawImage(image, 0, 0, width, height);
  const data = ctx.getImageData(0, 0, width, height).data;

  const count = width * height;
  const out: PixelArrays = {
    width,
    height,
    reduced: scale < 1,
    r: new Uint8Array(count),
    g: new Uint8Array(count),
    b: new Uint8Array(count),
    luma: new Uint8Array(count),
    h: new Uint16Array(count),
    s: new Uint8Array(count),
    v: new Uint8Array(count),
  };
  for (let i = 0, p = 0; i < count; i++, p += 4) {
    const r = data[p];
    const g = data[p + 1];
    const b = data[p + 2];
    out.r[i] = r;
    out.g[i] = g;
    out.b[i] = b;
    out.luma[i] = Math.round(0.299 * r + 0.587 * g + 0.114 * b);
    const max = Math.max(r, g, b);
    const min = Math.min(r, g, b);
    const range = max - min;
    out.v[i] = max;
    out.s[i] = max === 0 ? 0 : Math.round((range / max) * 255);
    let hue = 0;
    if (range > 0) {
      if (max === r) hue = ((g - b) / range) % 6;
      else if (max === g) hue = (b - r) / range + 2;
      else hue = (r - g) / range + 4;
      hue = Math.round(hue * 60);
      if (hue < 0) hue += 360;
    }
    out.h[i] = hue % 360;
  }
  return out;
}

/** Hue (0-359) at full saturation and brightness, as RGB. */
function hueColour(hue: number): [number, number, number] {
  const x = Math.round(255 * (1 - Math.abs(((hue / 60) % 2) - 1)));
  if (hue < 60) return [255, x, 0];
  if (hue < 120) return [x, 255, 0];
  if (hue < 180) return [0, 255, x];
  if (hue < 240) return [0, x, 255];
  if (hue < 300) return [x, 0, 255];
  return [255, 0, x];
}

/** The 256-entry curve of the level sweep: steep around `level`. */
export function sweepCurve({ level, width }: SweepSettings): Uint8Array {
  const curve = new Uint8Array(256);
  const steep = 255 / Math.max(1, width);
  for (let value = 0; value < 256; value++) {
    curve[value] = Math.min(255, Math.max(0, Math.round(128 + (value - level) * steep)));
  }
  return curve;
}

/** Fill RGBA pixels for one view. */
export function fillView(pixels: PixelArrays, view: ColourView, sweep: SweepSettings, out: Uint8ClampedArray) {
  const count = pixels.width * pixels.height;
  const grey = (source: Uint8Array, map?: Uint8Array) => {
    for (let i = 0, p = 0; i < count; i++, p += 4) {
      const value = map ? map[source[i]] : source[i];
      out[p] = value;
      out[p + 1] = value;
      out[p + 2] = value;
      out[p + 3] = 255;
    }
  };
  switch (view) {
    case "sweep":
      return grey(pixels.luma, sweepCurve(sweep));
    case "red":
      return grey(pixels.r);
    case "green":
      return grey(pixels.g);
    case "blue":
      return grey(pixels.b);
    case "saturation":
      return grey(pixels.s);
    case "value":
      return grey(pixels.v);
    case "hue": {
      const table = Array.from({ length: 360 }, (_, hue) => hueColour(hue));
      for (let i = 0, p = 0; i < count; i++, p += 4) {
        // Grey pixels have no hue: shown grey, not red.
        const [r, g, b] = pixels.s[i] < 8 ? [128, 128, 128] : table[pixels.h[i]];
        out[p] = r;
        out[p + 1] = g;
        out[p + 2] = b;
        out[p + 3] = 255;
      }
      return;
    }
  }
}

/** One view as a PNG blob address (revoke it when no longer shown). */
export async function renderView(pixels: PixelArrays, view: ColourView, sweep: SweepSettings): Promise<string> {
  const canvas = document.createElement("canvas");
  canvas.width = pixels.width;
  canvas.height = pixels.height;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("This browser cannot draw the image.");
  const image = ctx.createImageData(pixels.width, pixels.height);
  fillView(pixels, view, sweep, image.data);
  ctx.putImageData(image, 0, 0);
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
  if (!blob) throw new Error("The view could not be made.");
  return URL.createObjectURL(blob);
}
