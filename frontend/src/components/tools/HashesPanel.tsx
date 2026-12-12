"use client";
/**
 * HashesPanel.tsx  -  the file's fingerprints (the Hashes tab).
 *
 * WHAT IT DOES:
 *   Shows MD5, SHA-1 and SHA-256 with a Copy button each (for evidence notes
 *   or looking the file up elsewhere), plus the size and the extension check.
 *   Then the picture's "looks the same" fingerprints (pHash, dHash, aHash),
 *   which stay almost equal for a resized or re-saved copy.
 *
 * WHY "use client": copying uses the browser clipboard, and the button shows
 *   "Copied" for a moment.
 */

import { useState } from "react";

import type { AnalysisResult } from "@/types/api";

import { HowToRead, NotApplicable, Stat, ToolPanel } from "./PanelParts";
import VirusTotalCheck from "./VirusTotalCheck";

function HashRow({ name, value, note }: { name: string; value: string; note: string }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard can be blocked by the browser; the value is still selectable.
    }
  };
  return (
    <div className="grid grid-cols-[6rem_1fr_auto] items-center gap-4 border-t border-line py-3">
      <div>
        <p className="font-semibold text-ink">{name}</p>
        <p className="text-xs text-muted">{note}</p>
      </div>
      <p className="break-all font-mono text-sm text-ink">{value}</p>
      <button
        type="button"
        onClick={copy}
        className="w-20 rounded-md border border-line px-3 py-1.5 text-sm font-semibold text-iris transition-colors hover:border-iris"
      >
        {copied ? "Copied" : "Copy"}
      </button>
    </div>
  );
}

export default function HashesPanel({ result }: { result: AnalysisResult }) {
  const digest = result.digest;
  const intro = "Fingerprints of the exact file. Change a single byte and every hash changes completely.";

  if (!digest) {
    return (
      <ToolPanel title="Hashes" intro={intro}>
        <NotApplicable reason="The hashes could not be calculated." />
      </ToolPanel>
    );
  }

  return (
    <ToolPanel title="Hashes" intro={intro}>
      <div className="border-b border-line">
        <HashRow name="SHA-256" value={digest.sha256} note="Use this one" />
        <HashRow name="SHA-1" value={digest.sha1} note="For lookups only" />
        <HashRow name="MD5" value={digest.md5} note="For lookups only" />
      </div>

      <VirusTotalCheck sha256={digest.sha256} />

      {digest.perceptual && (
        <>
          <h3 className="mt-8 font-display text-base font-bold">Picture fingerprints</h3>
          <p className="mt-1 text-sm text-muted">
            Made from what the picture looks like, not its bytes, so a resized, re-saved or forwarded copy keeps
            (almost) the same value.
          </p>
          <div className="mt-3 border-b border-line">
            <HashRow name="pHash" value={digest.perceptual.phash} note="Most robust" />
            <HashRow name="dHash" value={digest.perceptual.dhash} note="Follows shading" />
            <HashRow name="aHash" value={digest.perceptual.ahash} note="Simplest" />
          </div>
        </>
      )}

      <dl className="mt-6 grid grid-cols-3 gap-x-8">
        <Stat label="File size" value={`${digest.size_bytes.toLocaleString()} bytes`} />
        <Stat label="Real type" value={result.file.mime_type} />
        <Stat
          label="Extension check"
          value={
            digest.extension_matches === null
              ? "No extension"
              : digest.extension_matches
                ? `.${digest.extension} matches`
                : <span className="text-warn">.{digest.extension} does not match</span>
          }
        />
      </dl>

      <HowToRead>
        <p>
          Record the SHA-256 in your notes to prove later that you examined this exact file. MD5 and SHA-1 are old
          and can be forged on purpose, but many databases still use them, so they are shown for searching.
        </p>
        <p className="mt-2">
          To tell whether two files show <strong className="text-ink">the same picture</strong>, compare their pHash:
          count the hex digits&rsquo; bits that differ. 0&ndash;5 = the same picture (re-saved, resized, slightly
          recoloured), 6&ndash;12 = probably the same with small edits, more = different pictures. A crop, a turn or a
          mirror image also changes it a lot. The values are the same as the common <code>imagehash</code> tool gives.
        </p>
      </HowToRead>
    </ToolPanel>
  );
}
