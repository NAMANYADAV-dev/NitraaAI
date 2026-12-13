/**
 * DemoPhoto.tsx  -  the real example photos used on the home page.
 *
 * WHAT IT DOES:
 *   Shows one of three real photos (in src/assets/demo/, made small as WebP):
 *
 *     fjord   tall sunset over a fjord  ->  the Hero's sample print
 *     dog     dog with a ball in a garden  ->  the "How it works" walkthrough
 *     alps    wide mountain valley  ->  the "Beyond the usual tools" cards
 *
 *   SOURCE: all three are from Unsplash (unsplash.com), used under the
 *   Unsplash License (free to use, credit not required). The footer credits
 *   Unsplash anyway. See also src/assets/demo/CREDITS.md.
 *
 *   next/image serves each one at the size it is shown (and as AVIF/WebP),
 *   so the page stays fast. The pins and marks drawn on top of them are an
 *   EXAMPLE result: the labels next to them say so.
 */

import Image, { type StaticImageData } from "next/image";

import alps from "@/assets/demo/alps-valley.webp";
import dog from "@/assets/demo/dog-garden.webp";
import fjord from "@/assets/demo/fjord-sunset.webp";

const PHOTOS: Record<DemoPhotoName, { src: StaticImageData; alt: string }> = {
  fjord: { src: fjord, alt: "Sunset over a fjord, seen from a grassy mountain slope" },
  dog: { src: dog, alt: "A brown and white dog running across a lawn with a ball in its mouth" },
  alps: { src: alps, alt: "A green mountain valley under a blue sky" },
};

export type DemoPhotoName = "fjord" | "dog" | "alps";

interface DemoPhotoProps {
  name: DemoPhotoName;
  /** Width classes, e.g. "w-56 sm:w-64". The height follows the photo. */
  className?: string;
  /** Rough shown width, so the browser downloads the right size. */
  sizes?: string;
  /** Load it straight away (only for the photo seen when the page opens). */
  priority?: boolean;
  /** Most demo photos are decoration next to text that explains them. */
  decorative?: boolean;
}

export default function DemoPhoto({ name, className = "", sizes = "260px", priority = false, decorative = true }: DemoPhotoProps) {
  const photo = PHOTOS[name];
  return (
    <Image
      src={photo.src}
      alt={decorative ? "" : photo.alt}
      sizes={sizes}
      priority={priority}
      placeholder="blur"
      className={`block h-auto ${className}`}
    />
  );
}
