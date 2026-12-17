/**
 * stego-filters.ts  -  the Hidden bits tab's viewer filters, made in the
 * browser (StegSolve-style). A view only: nothing here is scored.
 *
 * WHAT IT DOES:
 *   Turns the photo's exact pixel numbers into pictures that show the bits:
 *     plane    one bit (0 = lowest ... 7 = highest) of one colour.
 *              White = the bit is 1, black = 0. Hidden data in the low bits
 *              looks like flat, even noise where the picture should still
 *              show a little shape.
 *     xor      two planes combined: white where they differ. Bit 0 XOR bit 1
 *              of the same colour, or bit 0 of red XOR bit 0 of green, lets
 *              data written into only one of them stand out.
 *     random   every value 0-255 of each colour gets its own random colour.
 *              Areas that look flat in the photo (sky, a wall) fall apart
 *              into a different pattern where pixels were changed by even 1.
 *
 * WHY NOT THE COLOURS TAB'S READER (colour-views.ts):
 *   That one shrinks big photos and lets the browser apply the colour
 *   profile. Both change the lowest bits, which are exactly what we look at
 *   here. So this file reads the ORIGINAL file at its real size, with colour
 *   conversion and alpha premultiplying turned off. A very big photo is not
 *   shrunk: only its top part is read (simple hiding tools start writing at
 *   the top), and the panel says so.
 *
 * Nothing is sent anywhere.
 */

export type BitChannel = "red" | "green" | "blue" | "alpha";

export interface PlaneRef {
  channel: BitChannel;
  /** 0 = lowest bit ... 7 = highest. */
  bit: number;
}

export type StegoFilter =
  | { kind: "plane"; plane: PlaneRef }
  | { kind: "xor"; a: PlaneRef; b: PlaneRef }
  | { kind: "random"; seed: number };

/** Most pixels read at once (about 12 MP, ~100 MB of memory while drawing). */
export const MAX_PIXELS = 12_000_000;

export interface RawPixels {
  width: number;
  /** Rows read; less than fullHeight when the photo was too big. */
  height: number;
  fullWidth: number;
  fullHeight: number;
  /** True when only the top part was read. */
  cropped: boolean;
  /** True when some pixel is not fully opaque (then alpha has planes too). */
  hasAlpha: boolean;
  red: Uint8Array;
  green: Uint8Array;
  blue: Uint8Array;
  alpha: Uint8Array;
}

/**
 * Read the file's exact pixel numbers: real size, no colour profile applied,
 * no premultiplied alpha. Throws when the browser cannot decode the file
 * (e.g. HEIC in most browsers).
 */
export async function readRawPixels(file: Blob): Promise<RawPixels> {
  const bitmap = await createImageBitmap(file, {
    colorSpaceConversion: "none",
    premultiplyAlpha: "none",
  });
  try {
    const fullWidth = bitmap.width;
    const fullHeight = bitmap.height;
    const width = fullWidth;
    const height = Math.max(1, Math.min(fullHeight, Math.floor(MAX_PIXELS / Math.max(1, width))));

    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    if (!ctx) throw new Error("This browser cannot draw the image.");
    // Copy pixels 1:1 (top-left part when cropped): no smoothing, no scaling.
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(bitmap, 0, 0);
    const data = ctx.getImageData(0, 0, width, height).data;

    const count = width * height;
    const out: RawPixels = {
      width,
      height,
      fullWidth,
      fullHeight,
      cropped: height < fullHeight,
      hasAlpha: false,
      red: new Uint8Array(count),
      green: new Uint8Array(count),
      blue: new Uint8Array(count),
      alpha: new Uint8Array(count),
    };
    let hasAlpha = false;
    for (let i = 0, p = 0; i < count; i++, p += 4) {
      out.red[i] = data[p];
      out.green[i] = data[p + 1];
      out.blue[i] = data[p + 2];
      out.alpha[i] = data[p + 3];
      if (data[p + 3] !== 255) hasAlpha = true;
    }
    out.hasAlpha = hasAlpha;
    return out;
  } finally {
    bitmap.close();
  }
}

/** A small seeded random generator (mulberry32): the same seed, the same map. */
function random(seed: number): () => number {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** 256 random values 0-255, one per input value. */
export function randomMap(seed: number): Uint8Array {
  const next = random(seed);
  const map = new Uint8Array(256);
  for (let value = 0; value < 256; value++) map[value] = Math.floor(next() * 256);
  return map;
}

export interface FilterStats {
  /** For plane / xor: the share of white (1) pixels, 0-1. Null for random. */
  ones: number | null;
}

/** Fill RGBA pixels for one filter and return a small fact about it. */
export function fillFilter(pixels: RawPixels, filter: StegoFilter, out: Uint8ClampedArray): FilterStats {
  const count = pixels.width * pixels.height;

  if (filter.kind === "random") {
    // A different random map for each colour, so all three show.
    const maps = [randomMap(filter.seed), randomMap(filter.seed + 1), randomMap(filter.seed + 2)];
    for (let i = 0, p = 0; i < count; i++, p += 4) {
      out[p] = maps[0][pixels.red[i]];
      out[p + 1] = maps[1][pixels.green[i]];
      out[p + 2] = maps[2][pixels.blue[i]];
      out[p + 3] = 255;
    }
    return { ones: null };
  }

  const first = filter.kind === "plane" ? filter.plane : filter.a;
  const a = pixels[first.channel];
  const aBit = first.bit;
  const b = filter.kind === "xor" ? pixels[filter.b.channel] : null;
  const bBit = filter.kind === "xor" ? filter.b.bit : 0;

  let ones = 0;
  for (let i = 0, p = 0; i < count; i++, p += 4) {
    let bit = (a[i] >> aBit) & 1;
    if (b) bit ^= (b[i] >> bBit) & 1;
    ones += bit;
    const value = bit ? 255 : 0;
    out[p] = value;
    out[p + 1] = value;
    out[p + 2] = value;
    out[p + 3] = 255;
  }
  return { ones: count ? ones / count : 0 };
}

/** One filter as a PNG blob address (revoke it when no longer shown). */
export async function renderFilter(
  pixels: RawPixels,
  filter: StegoFilter,
): Promise<{ src: string; stats: FilterStats }> {
  const canvas = document.createElement("canvas");
  canvas.width = pixels.width;
  canvas.height = pixels.height;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("This browser cannot draw the image.");
  const image = ctx.createImageData(pixels.width, pixels.height);
  const stats = fillFilter(pixels, filter, image.data);
  ctx.putImageData(image, 0, 0);
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
  if (!blob) throw new Error("The view could not be made.");
  return { src: URL.createObjectURL(blob), stats };
}

/** "Red bit 0", "Red bit 0 ⊕ Green bit 0", "Random colours". */
export function filterLabel(filter: StegoFilter): string {
  const name = (ref: PlaneRef) => `${ref.channel[0].toUpperCase()}${ref.channel.slice(1)} bit ${ref.bit}`;
  if (filter.kind === "plane") return name(filter.plane);
  if (filter.kind === "xor") return `${name(filter.a)} ⊕ ${name(filter.b)}`;
  return "Random colours";
}
