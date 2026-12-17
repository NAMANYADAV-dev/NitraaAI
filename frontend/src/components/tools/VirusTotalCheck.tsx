"use client";
/**
 * VirusTotalCheck.tsx  -  "Check on VirusTotal" in the Hashes tab.
 *
 * WHAT IT DOES:
 *   A button that asks VirusTotal (through OUR server) whether it already
 *   knows this exact file, e.g. as malware hidden in an image. Says BEFORE
 *   the click what is sent: only the SHA-256, never the photo (the privacy
 *   page promises this). Nothing is sent until the button is pressed.
 *
 *   Then shows the answer: X of Y antivirus programs flag it (red), only
 *   "suspicious" (amber), known and clean (green), never seen (grey, with
 *   "this is normal"), or a calm message for setup / limit / network
 *   problems.
 *
 * Everything VirusTotal returns is shown as plain text; the only link is
 * VirusTotal's own report page, built by our server from the hash.
 */

import Link from "next/link";
import { useEffect, useState } from "react";

import { ApiRequestError, checkOnVirusTotal, isVirusTotalAvailable } from "@/lib/api-client";
import { onKeysChange } from "@/lib/user-keys";
import type { VirusTotalResult } from "@/types/api";

type State =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "done"; result: VirusTotalResult }
  | { kind: "error"; message: string };

function tone(result: VirusTotalResult): { box: string; title: string; text: string } {
  if (result.status === "found" && result.malicious > 0)
    return { box: "border-bad/40 bg-bad/5", title: "text-bad", text: "Flagged by antivirus programs" };
  if (result.status === "found" && result.suspicious > 0)
    return { box: "border-warn/40 bg-warn/5", title: "text-warn", text: "Called suspicious" };
  if (result.status === "found")
    return { box: "border-ok/40 bg-ok/5", title: "text-ok", text: "Known to VirusTotal, not flagged" };
  if (result.status === "not_found")
    return { box: "border-line bg-paper", title: "text-ink", text: "Not known to VirusTotal" };
  return { box: "border-line bg-paper", title: "text-ink", text: "Could not check" };
}

export default function VirusTotalCheck({ sha256 }: { sha256: string }) {
  // null = still asking our server whether a key is set up.
  const [available, setAvailable] = useState<boolean | null>(null);
  const [state, setState] = useState<State>({ kind: "idle" });

  // Asked on opening and again whenever the saved keys change (the visitor's
  // own VirusTotal key from Settings also makes the button work).
  const [keysVersion, setKeysVersion] = useState(0);
  useEffect(() => onKeysChange(() => setKeysVersion((n) => n + 1)), []);
  useEffect(() => {
    const controller = new AbortController();
    isVirusTotalAvailable(controller.signal).then((yes) => {
      if (!controller.signal.aborted) setAvailable(yes);
    });
    return () => controller.abort();
  }, [keysVersion]);

  const run = async () => {
    setState({ kind: "loading" });
    try {
      setState({ kind: "done", result: await checkOnVirusTotal(sha256) });
    } catch (err) {
      setState({
        kind: "error",
        message: err instanceof ApiRequestError ? err.message : "Something went wrong. Please try again.",
      });
    }
  };

  return (
    <section aria-labelledby="virustotal-title" className="mt-8 rounded-md border border-line p-5">
      <h3 id="virustotal-title" className="font-display text-base font-bold">
        Check on VirusTotal
      </h3>
      <p className="mt-1 text-sm leading-relaxed text-muted">
        Asks VirusTotal, which collects the verdicts of about 70 antivirus programs, whether it already knows this
        exact file. <strong className="font-semibold text-ink">Only the SHA-256 above is sent, never the photo</strong>,
        and only when you press the button.{" "}
        <Link href="/privacy#virustotal" className="font-medium text-iris underline underline-offset-2 hover:text-ink">
          What is sent
        </Link>
      </p>

      {available === false ? (
        <p className="mt-4 rounded-md border border-dashed border-line px-4 py-3 text-sm text-muted">
          <span className="font-semibold text-ink">Not set up on this server.</span> You can use your own free
          VirusTotal key: open Settings (the gear at the top right). The site owner can also set one in{" "}
          <code>backend/.env</code> (<code>VIRUSTOTAL_API_KEY</code>).
        </p>
      ) : (
        <button
          type="button"
          onClick={run}
          disabled={available === null || state.kind === "loading"}
          className="mt-4 rounded-md bg-iris px-4 py-2 text-sm font-semibold text-white transition-opacity hover:opacity-90 disabled:opacity-50"
        >
          {state.kind === "loading" ? "Checking…" : state.kind === "done" ? "Check again" : "Check on VirusTotal"}
        </button>
      )}

      {/* The answer is announced to screen readers when it arrives. */}
      <div aria-live="polite">
        {state.kind === "error" && (
          <p className="mt-4 rounded-md border border-line bg-paper px-4 py-3 text-sm text-ink">{state.message}</p>
        )}
        {state.kind === "done" && (
          <div className={`mt-4 rounded-md border px-4 py-3 ${tone(state.result).box}`}>
            <p className={`font-display font-bold ${tone(state.result).title}`}>{tone(state.result).text}</p>
            <p className="mt-1 text-sm leading-relaxed text-ink">{state.result.message}</p>
            {state.result.status === "found" && (
              <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-1 text-sm sm:grid-cols-4">
                <div>
                  <dt className="text-xs text-muted">Malicious</dt>
                  <dd className="font-semibold text-ink">
                    {state.result.malicious} of {state.result.engines}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-muted">Suspicious</dt>
                  <dd className="font-semibold text-ink">{state.result.suspicious}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted">Type</dt>
                  <dd className="break-words font-semibold text-ink">{state.result.type_description || "Unknown"}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted">First seen</dt>
                  <dd className="font-semibold text-ink">{state.result.first_seen ?? "Unknown"}</dd>
                </div>
              </dl>
            )}
            {state.result.report_url && (
              <a
                href={state.result.report_url}
                target="_blank"
                rel="noopener noreferrer"
                className="mt-3 inline-block text-sm font-medium text-iris underline underline-offset-2 hover:text-ink"
              >
                Open the VirusTotal page<span className="sr-only"> (opens in a new tab)</span>
              </a>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
