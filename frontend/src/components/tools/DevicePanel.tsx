"use client";
/**
 * DevicePanel.tsx  -  the Device tab: facts about the phone that took the
 * photo. Sections 1-3 are facts from public lists, no AI and no guessing
 * (the user's rule, 2026-12-13). Section 4 is the one AI part (2026-12-16).
 *
 * WHAT IT SHOWS, top to bottom:
 *   1. What the photo says: the phone's make/model and the software version
 *      its own Software tag states ("iOS 17.2.1"), or that it states none.
 *   2. Security updates (endoflife.date): one card for the phone model, one
 *      for the software version - "updates ended 22 Apr 2026", "newest is
 *      17.7.7, the photo has 17.2.1".
 *   3. Known security bugs in that version (NVD): counts by severity, the
 *      ones on CISA's "used in real attacks" list first, then the most
 *      severe others, each with "fixed in" and a link to its NVD page.
 *   4. In plain words (Google Gemini, ONLY for an old phone): what those
 *      bugs mean for a normal person and what to do. Clearly marked as an
 *      AI answer; severity, "used in attacks" and "fixed in" next to each
 *      bug are OUR facts from NVD/CISA, not the AI's.
 *   5. How to read it: today's status of the model/version, not this
 *      phone's installed updates; known bugs do not mean it was hacked.
 *
 * None of this changes the risk score (an old phone does not make a photo
 * fake), so the tab has no findings. Texts from NVD/endoflife.date are
 * shown as plain text (React escapes them).
 *
 * WHY "use client": "Show all" buttons keep a little state.
 */

import Link from "next/link";
import { useState, type ReactNode } from "react";

import { deviceName } from "@/lib/format";
import type {
  AnalysisResult,
  CveItem,
  CveReport,
  CveSeverity,
  ExplainedBug,
  SupportEntry,
  SupportInfo,
  VulnExplanation,
} from "@/types/api";

import { HowToRead, NotApplicable, ToolPanel } from "./PanelParts";

const OS_NAMES = { ios: "iOS", ipados: "iPadOS", android: "Android" } as const;
const FIRST_EXPLOITED = 5;            // exploited bugs shown before "Show all"

const SEVERITY_LOOK: Record<CveSeverity, { label: string; text: string; dot: string }> = {
  critical: { label: "Critical", text: "text-bad", dot: "bg-bad" },
  high: { label: "High", text: "text-bad", dot: "bg-bad/70" },
  medium: { label: "Medium", text: "text-warn", dot: "bg-warn" },
  low: { label: "Low", text: "text-iris", dot: "bg-iris" },
  unknown: { label: "No score", text: "text-muted", dot: "bg-muted" },
};

/** "2026-04-22" -> "22 Apr 2026" (read as a calendar day, no time zone shift). */
function day(iso: string | null): string | null {
  if (!iso) return null;
  const date = new Date(`${iso.slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return null;
  return date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

function isPast(iso: string | null): boolean {
  return !!iso && new Date(`${iso.slice(0, 10)}T00:00:00Z`).getTime() <= Date.now();
}

function Outside({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className="font-medium text-iris underline underline-offset-2 hover:text-ink">
      {children}
      <span className="sr-only"> (opens in a new tab)</span>
    </a>
  );
}

function Message({ title, children }: { title: string; children: ReactNode }) {
  return (
    <p className="rounded-md border border-dashed border-line px-5 py-4 text-sm leading-relaxed text-muted">
      <span className="font-semibold text-ink">{title}</span> {children}
    </p>
  );
}

function SectionTitle({ id, children }: { id: string; children: ReactNode }) {
  return (
    <h3 id={id} className="font-display text-lg font-bold">
      {children}
    </h3>
  );
}

// ---------------------------------------------------------------------------
// 1. What the photo says
// ---------------------------------------------------------------------------
function PhotoSays({ result }: { result: AnalysisResult }) {
  const make = result.metadata?.camera_make;
  const model = result.metadata?.camera_model;
  const software = result.device_software;
  const rawSoftware = result.metadata?.software;
  const phone = deviceName(make, model);

  return (
    <dl className="grid grid-cols-2 gap-x-8">
      <div className="border-t border-line py-3">
        <dt className="text-sm text-muted">Phone or camera</dt>
        <dd className="mt-0.5 font-semibold text-ink">{phone || "Not named in the photo"}</dd>
      </div>
      <div className="border-t border-line py-3">
        <dt className="text-sm text-muted">Software version</dt>
        <dd className="mt-0.5 font-semibold text-ink">
          {software ? `${OS_NAMES[software.os]} ${software.version}` : "Not stated in the photo"}
        </dd>
        {!software && rawSoftware && (
          <dd className="mt-0.5 text-xs leading-relaxed text-muted">
            The Software tag says &ldquo;<span className="break-words">{rawSoftware}</span>&rdquo;, which is not a system
            version, so nothing is guessed.
          </dd>
        )}
      </div>
    </dl>
  );
}

// ---------------------------------------------------------------------------
// 2. Security updates (endoflife.date)
// ---------------------------------------------------------------------------
function updatesLine(entry: SupportEntry): { text: string; tone: string } {
  const until = day(entry.security_until);
  if (entry.security_updates === "ended") {
    return { text: until ? `Security updates ended ${until}` : "Security updates have ended", tone: "text-bad" };
  }
  if (entry.security_updates === "yes") {
    return {
      text: until && !isPast(entry.security_until) ? `Gets security updates until ${until}` : "Gets security updates",
      tone: "text-ok",
    };
  }
  return { text: "Update status not known", tone: "text-muted" };
}

function SupportCard({ entry, kind }: { entry: SupportEntry; kind: "Phone" | "Software" }) {
  const line = updatesLine(entry);
  const released = day(entry.release_date);
  const upgradesUntil = day(entry.upgrades_until);

  return (
    <article className="flex flex-col rounded-md border border-line p-5">
      <p className="text-xs font-semibold uppercase tracking-[0.08em] text-muted">{kind}</p>
      <p className="mt-1 font-display text-xl font-bold">{entry.name}</p>
      <p className={`mt-2 font-semibold ${line.tone}`}>{line.text}</p>
      <ul className="mt-2 space-y-1 text-sm leading-relaxed text-muted">
        {entry.latest_version && (
          <li>
            Newest {entry.name}.x: <span className="font-semibold text-ink">{entry.latest_version}</span>
            {entry.photo_version && (
              <>
                {" "}
                · the photo has{" "}
                <span className={`font-semibold ${entry.behind_latest ? "text-warn" : "text-ok"}`}>
                  {entry.photo_version}
                  {entry.behind_latest ? " (older)" : " (newest)"}
                </span>
              </>
            )}
          </li>
        )}
        {entry.upgrades_ended === true && (
          <li>No new major versions{upgradesUntil ? ` since ${upgradesUntil}` : ""}, only fixes</li>
        )}
        {entry.upgrades_ended === false && upgradesUntil && <li>New versions until {upgradesUntil}</li>}
        {released && <li>Released {released}</li>}
      </ul>
      <p className="mt-auto pt-3 text-xs text-muted">
        Source: <Outside href={entry.page_url}>{entry.page_url.replace("https://", "")}</Outside>
      </p>
    </article>
  );
}

function SupportSection({ support }: { support: SupportInfo | null | undefined }) {
  if (!support || support.status === "disabled") {
    return <Message title="Not checked.">The security update check is switched off on this server.</Message>;
  }
  if (support.status === "unavailable") {
    return <Message title="Could not check right now.">{support.reason ?? "endoflife.date did not answer."}</Message>;
  }
  if (support.status !== "found") {
    return <Message title="Not on the lists.">{support.reason ?? "Nothing to look up."}</Message>;
  }
  return (
    <>
      <div className="grid grid-cols-2 gap-4">
        {support.device ? <SupportCard entry={support.device} kind="Phone" /> : null}
        {support.software ? <SupportCard entry={support.software} kind="Software" /> : null}
      </div>
      {support.reason && <p className="mt-3 text-sm leading-relaxed text-muted">{support.reason}</p>}
    </>
  );
}

// ---------------------------------------------------------------------------
// 3. Known security bugs (NVD + CISA)
// ---------------------------------------------------------------------------
function CveRow({ item }: { item: CveItem }) {
  const look = SEVERITY_LOOK[item.severity];
  const since = day(item.exploited_since);
  return (
    <li className="border-t border-line py-3">
      <p className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <Outside href={item.url}>
          <span className="font-mono text-sm">{item.id}</span>
        </Outside>
        <span className={`text-sm font-semibold ${look.text}`}>
          {look.label}
          {item.score !== null ? ` ${item.score.toFixed(1)}` : ""}
        </span>
        {item.fixed_in && <span className="text-sm text-muted">fixed in {item.fixed_in}</span>}
        {item.exploited && since && <span className="text-sm text-muted">on CISA&rsquo;s list since {since}</span>}
      </p>
      {item.summary && <p className="mt-1 text-sm leading-relaxed text-muted">{item.summary}</p>}
    </li>
  );
}

function SeverityCounts({ report }: { report: CveReport }) {
  // "No score" only when some bugs have none, so the row has 4 or 5 boxes.
  const levels = (["critical", "high", "medium", "low", "unknown"] as CveSeverity[]).filter(
    (level) => level !== "unknown" || (report.by_severity.unknown ?? 0) > 0,
  );
  return (
    <dl className={`grid gap-4 ${levels.length === 5 ? "grid-cols-5" : "grid-cols-4"}`}>
      {levels.map((level) => (
          <div key={level} className="border-t border-line py-3">
            <dt className="flex items-center gap-2 text-sm text-muted">
              <span aria-hidden className={`size-2 rounded-full ${SEVERITY_LOOK[level].dot}`} />
              {SEVERITY_LOOK[level].label}
            </dt>
            <dd className="mt-0.5 font-display text-2xl font-bold tabular-nums">{report.by_severity[level] ?? 0}</dd>
          </div>
        ))}
    </dl>
  );
}

function CveSection({ report, osName }: { report: CveReport | null | undefined; osName: string }) {
  const [showAll, setShowAll] = useState(false);

  if (!report || report.status === "disabled") {
    return <Message title="Not checked.">The known-bug lookup is switched off on this server.</Message>;
  }
  if (report.status === "skipped") {
    return (
      <Message title="Not looked up.">
        The photo does not state which software version the phone ran, so its known bugs cannot be looked up. We never
        guess the version.
      </Message>
    );
  }
  if (report.status === "busy" || report.status === "unavailable") {
    return <Message title="Could not check right now.">{report.reason ?? "NVD did not answer."}</Message>;
  }
  if (report.status === "none") {
    return (
      <Message title="No known bugs listed.">
        NVD lists no bugs with version data for {osName}. New bugs get their version data slowly, so this is not a
        promise that there are none.
      </Message>
    );
  }

  const exploited = showAll ? report.exploited : report.exploited.slice(0, FIRST_EXPLOITED);
  return (
    <>
      <p className="leading-relaxed">
        <span className="font-display text-3xl font-extrabold tabular-nums">{report.total.toLocaleString("en-GB")}</span>{" "}
        <span className="text-muted">known bugs, fixed in later versions</span>
        {report.exploited_count > 0 && (
          <>
            <span className="text-muted"> · </span>
            <span className="font-display text-3xl font-extrabold tabular-nums text-bad">{report.exploited_count}</span>{" "}
            <span className="font-semibold text-bad">used in real attacks</span>
          </>
        )}
      </p>
      <div className="mt-4">
        <SeverityCounts report={report} />
      </div>

      {report.exploited.length > 0 && (
        <section aria-labelledby="cve-exploited" className="mt-6">
          <h4 id="cve-exploited" className="font-display text-base font-bold">
            Used in real attacks
          </h4>
          <p className="mt-0.5 text-sm text-muted">
            On the{" "}
            <Outside href="https://www.cisa.gov/known-exploited-vulnerabilities-catalog">CISA Known Exploited Vulnerabilities list</Outside>
            , newest first.
          </p>
          <ul className="mt-2">
            {exploited.map((item) => (
              <CveRow key={item.id} item={item} />
            ))}
          </ul>
          {report.exploited.length > FIRST_EXPLOITED && (
            <button
              type="button"
              aria-expanded={showAll}
              onClick={() => setShowAll(!showAll)}
              className="mt-2 text-sm font-semibold text-iris underline decoration-iris/30 underline-offset-4 hover:decoration-iris"
            >
              {showAll ? "Show fewer" : `Show all ${report.exploited.length}`}
            </button>
          )}
        </section>
      )}

      {report.top.length > 0 && (
        <details className="mt-6 rounded-md border border-line px-5 py-3">
          <summary className="cursor-pointer font-display text-base font-bold">
            The {report.top.length} most severe other bugs
          </summary>
          <ul className="mt-2">
            {report.top.map((item) => (
              <CveRow key={item.id} item={item} />
            ))}
          </ul>
        </details>
      )}
    </>
  );
}

// ---------------------------------------------------------------------------
// 4. In plain words (Google Gemini, only for an old phone)
// ---------------------------------------------------------------------------
function AiBadge() {
  return <span className="rounded-sm bg-iris-soft px-1.5 py-0.5 text-xs font-semibold text-iris">AI explanation</span>;
}

function ExplainedRow({ bug }: { bug: ExplainedBug }) {
  const look = SEVERITY_LOOK[bug.severity];
  return (
    <li className="flex gap-3 border-t border-line py-3">
      <span aria-hidden className={`mt-2 size-2 shrink-0 rounded-full ${look.dot}`} />
      <div className="min-w-0">
        <p className="leading-relaxed text-ink">{bug.what_it_means}</p>
        <p className="mt-1 flex flex-wrap items-baseline gap-x-3 gap-y-1 text-xs">
          <Outside href={bug.url}>
            <span className="font-mono">{bug.id}</span>
          </Outside>
          <span className={`font-semibold ${look.text}`}>{look.label}</span>
          {bug.exploited && <span className="font-semibold text-bad">Used in real attacks</span>}
          {bug.fixed_in && <span className="text-muted">fixed in {bug.fixed_in}</span>}
        </p>
      </div>
    </li>
  );
}

function PlainWordsSection({ vulns }: { vulns: VulnExplanation }) {
  if (vulns.status === "disabled") {
    return <Message title="Not explained.">{vulns.reason ?? "Bug explanations are not set up on this server."}</Message>;
  }
  if (vulns.status === "busy" || vulns.status === "unavailable") {
    return (
      <Message title="No explanation right now.">
        {vulns.reason ?? "The AI did not answer."} The bug list above is complete without it.
      </Message>
    );
  }

  return (
    <article className="rounded-md border border-line bg-paper p-5">
      <div className="flex flex-wrap items-center gap-2">
        <AiBadge />
        {vulns.phone && (
          <span className="text-sm text-muted">
            for <span className="font-semibold text-ink">{vulns.phone}</span>
            {vulns.software ? ` on ${vulns.software}` : ""}
          </span>
        )}
      </div>
      {vulns.summary && <p className="mt-3 font-display text-lg font-bold leading-snug">{vulns.summary}</p>}

      {vulns.bugs.length > 0 && (
        <ul className="mt-3" aria-label="What each bug means">
          {vulns.bugs.map((bug) => (
            <ExplainedRow key={bug.id} bug={bug} />
          ))}
        </ul>
      )}

      {vulns.advice && (
        <div className="mt-4 rounded-md border-l-4 border-warn bg-warn/10 px-4 py-3">
          <p className="text-xs font-semibold uppercase tracking-[0.08em] text-warn">What to do</p>
          <p className="mt-1 leading-relaxed text-ink">{vulns.advice}</p>
        </div>
      )}

      <p className="mt-4 text-xs leading-relaxed text-muted">
        {vulns.note} Severity, &ldquo;used in real attacks&rdquo; and &ldquo;fixed in&rdquo; come from NVD and CISA,
        not from the AI. Only the phone name, software version and the public bug list were sent to Google Gemini,
        never the photo.
      </p>
    </article>
  );
}

// ---------------------------------------------------------------------------
// The tab
// ---------------------------------------------------------------------------
export default function DevicePanel({ result }: { result: AnalysisResult }) {
  const support = result.device_support;
  const report = result.device_cves;
  const vulns = result.device_vulns;
  const software = result.device_software;
  const osName = software ? `${OS_NAMES[software.os]} ${software.version}` : "this version";

  const intro =
    "Facts about the phone that took the photo, from public lists: does it still get security updates, and which known security bugs does its software version have. For an old phone, an AI then explains those bugs in plain words. This never changes the risk score.";

  if (support === undefined && report === undefined) {
    return (
      <ToolPanel title="Device" intro={intro}>
        <NotApplicable reason="This server does not check devices yet." />
      </ToolPanel>
    );
  }

  return (
    <ToolPanel title="Device" intro={intro}>
      <section aria-labelledby="device-says">
        <SectionTitle id="device-says">What the photo says</SectionTitle>
        <div className="mt-2">
          <PhotoSays result={result} />
        </div>
      </section>

      <section aria-labelledby="device-updates" className="mt-8">
        <SectionTitle id="device-updates">Security updates</SectionTitle>
        <div className="mt-3">
          <SupportSection support={support} />
        </div>
      </section>

      <section aria-labelledby="device-bugs" className="mt-8">
        <SectionTitle id="device-bugs">Known security bugs{software ? ` in ${osName}` : ""}</SectionTitle>
        <div className="mt-3">
          <CveSection report={report} osName={osName} />
        </div>
      </section>

      {vulns && vulns.status !== "skipped" && (
        <section aria-labelledby="device-plain" className="mt-8">
          <SectionTitle id="device-plain">In plain words</SectionTitle>
          <p className="mt-0.5 text-sm text-muted">
            Shown only for an old phone: its updates have ended, or its version has bugs used in real attacks.
          </p>
          <div className="mt-3">
            <PlainWordsSection vulns={vulns} />
          </div>
        </section>
      )}

      <HowToRead>
        <p>
          These describe the phone model and software version <strong className="text-ink">as they are today</strong>,
          not which updates this particular phone had installed. &ldquo;Known bugs&rdquo; were found in this version
          and fixed in later ones: <strong className="text-ink">it does not mean the phone was hacked</strong>, and an
          old phone does not make a photo fake.
          {software?.os === "android" &&
            " For Android, the phone maker's monthly patches may have fixed some of them; the photo does not say which."}{" "}
          NVD adds version data to new bugs slowly, so the count is a minimum. Like all metadata, the phone name and
          version in the photo can be changed by anyone.
        </p>
        <p className="mt-2">
          Sources: endoflife.date, NVD (NIST) and CISA; the plain-words part is Google Gemini&rsquo;s AI answer and can
          simplify or miss details. What is sent to them:{" "}
          <Link href="/privacy#device-facts" className="font-medium text-iris underline underline-offset-2 hover:text-ink">
            privacy page
          </Link>
          .
        </p>
      </HowToRead>
    </ToolPanel>
  );
}
