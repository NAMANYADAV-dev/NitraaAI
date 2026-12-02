/**
 * LightTable.tsx  -  the "plate" an image sits on, with rulers on two edges.
 *
 * WHAT IT DOES:
 *   Draws a pale plate with a ruler along its top and left side, like an
 *   evidence photograph. Whatever you put inside (the upload box, the image
 *   preview) appears on the plate. It is the signature look of NetraAI.
 *
 *   Pure layout: no state, no logic, so it needs no "use client".
 */

import type { ReactNode } from "react";

export default function LightTable({ children }: { children: ReactNode }) {
  return (
    <div className="relative rounded-sm border border-line bg-surface pl-9 pt-9">
      {/* The two rulers. aria-hidden: they are decoration for screen readers. */}
      <span aria-hidden className="ruler-x left-9 right-0 top-0" />
      <span aria-hidden className="ruler-y bottom-0 left-0 top-9" />
      {children}
    </div>
  );
}
