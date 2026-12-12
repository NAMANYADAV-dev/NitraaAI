/**
 * ContentCredentialsBox.tsx  -  Content Credentials (C2PA), in the Metadata tab.
 *
 * WHAT IT SHOWS:
 *   The signed record some cameras, phones, editors and AI tools put in the
 *   image (backend/app/services/security/c2pa_check.py):
 *     - one coloured answer: checks out (green), changed after signing or
 *       not checking out (red), AI-made (red), stored online or damaged
 *       (grey);
 *     - who signed it, with what app, what kind of picture it says it is;
 *     - the recorded steps (created, cropped ...) and the images it was
 *       made from.
 *   With no record, one quiet line: most images have none.
 *
 * Everything in the record was written by whoever made the file, so it is
 * shown as plain text only, and the box says the signer was NOT checked
 * against the official trust list.
 */

import type { C2paResult } from "@/types/api";

type Tone = "ok" | "bad" | "plain";

/** Failure codes that mean the picture itself changed (as in c2pa_check.py). */
const CHANGED = ["assertion.dataHash.mismatch", "assertion.boxesHash.mismatch", "assertion.bmffHash.mismatch"];

function answer(c2pa: C2paResult): { tone: Tone; title: string; text: string } {
  switch (c2pa.status) {
    case "invalid":
      return {
        tone: "bad",
        title: c2pa.failure_codes.some((code) => CHANGED.includes(code))
          ? "Changed after it was signed"
          : "The record does not check out",
        text: `It fails: ${c2pa.failures.join("; ")}.`,
      };
    case "remote":
      return {
        tone: "plain",
        title: "Stored online, not checked",
        text: `The file points to a record kept on another server${c2pa.remote_host ? ` (${c2pa.remote_host})` : ""}. For safety our server never follows links found in an image.`,
      };
    case "unreadable":
      return {
        tone: "plain",
        title: "The record is damaged",
        text: "There is Content Credentials data, but it is broken. Software that does not understand it can damage it, and so can a deliberate edit.",
      };
    default:
      return c2pa.ai
        ? { tone: "bad", title: "Signed as AI-made", text: `The record says the picture was ${c2pa.source_words}. The record checks out.` }
        : { tone: "ok", title: "The record checks out", text: "The picture has not changed since it was signed." };
  }
}

const BOX: Record<Tone, string> = {
  ok: "border-ok/40 bg-ok/5",
  bad: "border-bad/40 bg-bad/5",
  plain: "border-line bg-paper",
};
const TITLE: Record<Tone, string> = { ok: "text-ok", bad: "text-bad", plain: "text-ink" };

export default function ContentCredentialsBox({ c2pa }: { c2pa?: C2paResult | null }) {
  if (!c2pa) return null;

  if (!c2pa.present) {
    return (
      <p className="mt-6 border-t border-line pt-4 text-sm leading-relaxed text-muted">
        <span className="font-semibold text-ink">No Content Credentials (C2PA).</span> Most images have none: only
        some newer cameras, phones, editors and AI tools sign them, and most websites remove them.
      </p>
    );
  }

  const { tone, title, text } = answer(c2pa);
  const rows: [string, string][] = [];
  const add = (label: string, value: string) => {
    if (value) rows.push([label, value]);
  };
  add("Signed by", [c2pa.signer, c2pa.signer_org && c2pa.signer_org !== c2pa.signer ? c2pa.signer_org : ""].filter(Boolean).join(", "));
  add("Signed at", c2pa.signed_at);
  add("Made with", c2pa.generator);
  add("Says the picture is", c2pa.source_words || c2pa.source_type);
  add("Title in the record", c2pa.title);
  add("Signed steps", c2pa.manifests > 1 ? `${c2pa.manifests} records, one per signed save` : "");

  return (
    <div className="mt-6 border-t border-line pt-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-semibold text-ink">Content Credentials</h3>
        <p className="text-sm text-muted">C2PA · signed record</p>
      </div>
      <p className="mt-1 max-w-[70ch] text-sm leading-relaxed text-muted">
        A signed record of who made the image and what was done to it. Changing the picture afterwards breaks the
        signature.
      </p>

      <div className={`mt-4 rounded-md border px-4 py-3 ${BOX[tone]}`}>
        <p className={`font-display font-bold ${TITLE[tone]}`}>{title}</p>
        <p className="mt-1 text-sm leading-relaxed text-ink">{text}</p>
      </div>

      {rows.length > 0 && (
        <dl className="mt-2 grid gap-x-10 md:grid-cols-2">
          {rows.map(([label, value]) => (
            <div key={label} className="border-t border-line py-3 first:border-t-0 md:[&:nth-child(2)]:border-t-0">
              <dt className="text-sm text-muted">{label}</dt>
              <dd className="mt-0.5 break-words font-mono text-sm text-ink">{value}</dd>
            </div>
          ))}
        </dl>
      )}

      {c2pa.actions.length > 0 && (
        <>
          <p className="mt-4 text-sm font-semibold text-ink">What the record says was done</p>
          <ol className="mt-2 space-y-1.5 text-sm">
            {c2pa.actions.map((step, index) => (
              <li key={index} className="flex flex-wrap gap-x-2">
                <span className="text-muted">{index + 1}.</span>
                <span className="font-medium text-ink">{step.action}</span>
                {step.software && <span className="text-muted">with {step.software}</span>}
                {step.when && <span className="font-mono text-xs text-muted">{step.when}</span>}
              </li>
            ))}
          </ol>
        </>
      )}

      {c2pa.ingredients.length > 0 && (
        <>
          <p className="mt-4 text-sm font-semibold text-ink">Made from these images</p>
          <ul className="mt-2 space-y-1 font-mono text-xs text-ink">
            {c2pa.ingredients.map((name, index) => (
              <li key={index} className="break-all">{name}</li>
            ))}
          </ul>
        </>
      )}

      {(c2pa.status === "valid" || c2pa.status === "invalid") && (
        <p className="mt-4 max-w-[70ch] text-sm leading-relaxed text-muted">
          The signer is who the certificate claims to be: it was not checked against the official C2PA trust list,
          and anyone can sign with a certificate of their own. To see the record as the C2PA&apos;s own tool shows
          it, upload the file at contentcredentials.org/verify.
        </p>
      )}
    </div>
  );
}
