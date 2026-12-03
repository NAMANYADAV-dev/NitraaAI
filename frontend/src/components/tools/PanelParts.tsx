/**
 * PanelParts.tsx  -  small building blocks shared by every tool panel.
 *
 *   ToolPanel      the white card each tab's details sit in, with a heading
 *                  and a one-line "what this checks" explanation
 *   Stat           one labelled number or value ("Quality  90")
 *   NotApplicable  the calm message for tools that do not apply to this file
 *   HowToRead      a short, honest "how to read this" note
 */

import type { ReactNode } from "react";

export function ToolPanel({ title, intro, children }: { title: string; intro: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="rounded-md border border-line bg-surface p-8">
      <h2 className="font-display text-2xl font-extrabold tracking-[-0.02em]">{title}</h2>
      <p className="mt-1.5 max-w-[70ch] text-sm leading-relaxed text-muted">{intro}</p>
      <div className="mt-6">{children}</div>
    </section>
  );
}

export function Stat({ label, value, mono = false }: { label: string; value: ReactNode; mono?: boolean }) {
  return (
    <div className="border-t border-line py-3">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className={`mt-0.5 break-words font-semibold text-ink ${mono ? "font-mono text-sm" : ""}`}>{value}</dd>
    </div>
  );
}

export function NotApplicable({ reason }: { reason: string }) {
  return (
    <p className="rounded-md border border-dashed border-line px-5 py-4 text-sm leading-relaxed text-muted">
      <span className="font-semibold text-ink">Not applicable.</span> {reason}
    </p>
  );
}

export function HowToRead({ children }: { children: ReactNode }) {
  return (
    <div className="mt-6 rounded-md bg-paper px-5 py-4 text-sm leading-relaxed text-muted">
      <p className="mb-1 font-semibold text-ink">How to read this</p>
      {children}
    </div>
  );
}
