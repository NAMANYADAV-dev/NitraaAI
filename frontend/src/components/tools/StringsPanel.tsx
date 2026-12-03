"use client";
/**
 * StringsPanel.tsx  -  readable text found inside the file (the Strings tab).
 *
 * WHAT IT DOES:
 *   - Warning boxes first: code-like text (red) and data after the end of
 *     the image (amber), because those matter most.
 *   - Web and email addresses found.
 *   - Every string in a searchable table, with where it was found and its
 *     byte position. Code-like strings are highlighted.
 *
 * SAFETY: all of this text came from inside an untrusted file. React shows
 *   it as plain text, and addresses are NOT made into clickable links, so
 *   nobody opens a malicious URL by accident.
 *
 * WHY "use client": the search box is state.
 */

import { useState } from "react";

import type { AnalysisResult, FoundString } from "@/types/api";

import { HowToRead, Stat, ToolPanel } from "./PanelParts";

const REGION_LABEL: Record<FoundString["region"], string> = {
  metadata: "Metadata",
  "after-end": "After the end",
  file: "File",
};

export default function StringsPanel({ result }: { result: AnalysisResult }) {
  const [query, setQuery] = useState("");
  const strings = result.strings;
  const intro =
    "Looks for readable text inside the file's text blocks and after the end of the image, where code and hidden data are often tucked away.";

  if (!strings) {
    return <ToolPanel title="Strings" intro={intro}>{null}</ToolPanel>;
  }

  // Offsets of code-like strings, to highlight them in the table.
  const codeOffsets = new Set(strings.code_like.map((s) => s.offset));
  const shown = strings.strings.filter((s) => s.text.toLowerCase().includes(query.trim().toLowerCase()));

  return (
    <ToolPanel title="Strings" intro={intro}>
      {strings.code_like.length > 0 && (
        <div className="mb-4 rounded-md border border-bad/40 bg-bad/5 px-5 py-4 text-sm">
          <p className="font-semibold text-bad">Code or commands found</p>
          <ul className="mt-2 space-y-1">
            {strings.code_like.slice(0, 5).map((s) => (
              <li key={s.offset} className="break-all font-mono text-xs text-ink">
                {s.text}
              </li>
            ))}
          </ul>
        </div>
      )}
      {strings.bytes_after_end > 0 && (
        <div className="mb-4 rounded-md border border-warn/40 bg-warn/5 px-5 py-4 text-sm">
          <p className="font-semibold text-warn">
            {strings.bytes_after_end.toLocaleString()} bytes hidden after the end of the image
          </p>
          <p className="mt-1 text-muted">Image viewers never show this part of the file.</p>
        </div>
      )}

      <dl className="grid grid-cols-3 gap-x-8">
        <Stat label="Strings found" value={strings.total_found} />
        <Stat label="Web addresses" value={strings.urls.length ? strings.urls.join(", ") : "None"} mono={strings.urls.length > 0} />
        <Stat label="Email addresses" value={strings.emails.length ? strings.emails.join(", ") : "None"} mono={strings.emails.length > 0} />
      </dl>

      <div className="mt-8 flex items-center justify-between gap-4">
        <h3 className="font-display text-lg font-bold">All strings</h3>
        <input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search text"
          aria-label="Search the strings"
          className="w-64 rounded-md border border-line bg-paper px-3 py-2 text-sm outline-none focus:border-iris"
        />
      </div>

      {strings.strings.length === 0 ? (
        <p className="mt-3 text-sm text-muted">No readable text was found in the file&rsquo;s text blocks.</p>
      ) : (
        <div className="mt-3 max-h-96 overflow-auto rounded-sm border border-line">
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 bg-paper">
              <tr>
                <th scope="col" className="px-4 py-2.5 font-semibold">Text</th>
                <th scope="col" className="w-36 px-4 py-2.5 font-semibold">Where</th>
                <th scope="col" className="w-28 px-4 py-2.5 text-right font-semibold">Byte</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {shown.map((s) => (
                <tr key={s.offset} className={codeOffsets.has(s.offset) ? "bg-bad/5" : ""}>
                  <td className={`break-all px-4 py-2 font-mono text-xs ${codeOffsets.has(s.offset) ? "text-bad" : "text-ink"}`}>
                    {s.text}
                  </td>
                  <td className="px-4 py-2 text-muted">{REGION_LABEL[s.region]}</td>
                  <td className="px-4 py-2 text-right font-mono text-xs text-muted">{s.offset.toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {shown.length === 0 && <p className="px-4 py-3 text-sm text-muted">Nothing matches &ldquo;{query}&rdquo;.</p>}
        </div>
      )}

      <HowToRead>
        Normal photos contain a few strings such as the camera name or the colour profile
        (&ldquo;ICC_PROFILE&rdquo;). Program code, commands or long text after the end of the image are not normal in
        a photo and are a sign that something was hidden in it.
      </HowToRead>
    </ToolPanel>
  );
}
