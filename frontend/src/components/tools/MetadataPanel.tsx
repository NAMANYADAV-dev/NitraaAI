/**
 * MetadataPanel.tsx  -  shows the metadata tool's full result (Phase 2).
 *
 * WHAT IT DOES:
 *   Three parts, using the `metadata` field of the analysis result:
 *     1. Key facts: camera, software, date taken, date last saved.
 *     2. Location: the GPS position, with a link that opens it on
 *        OpenStreetMap (a free map, no account needed).
 *     3. Worked out from the tags (the "Composite" group): megapixels,
 *        35 mm equivalent, light value, full dates ... values no single
 *        tag holds, computed by the backend (composite.py).
 *     4. How the file is stored (the "File" group): encoding, colour
 *        sub-sampling, bit depth ... read from the image header, so it is
 *        shown even when the photo has no EXIF.
 *     5. Maker notes: the camera maker's private block. Which maker's
 *        signature it carries (and whether that fits the Make tag), its
 *        size, and any values that could be decoded (maker_notes.py).
 *        Hidden when the photo has none; the findings already say so.
 *     5b. XMP: the second metadata block (xmp.py). The AI label (if any),
 *        who made the file and when, document IDs, files pasted in, the
 *        edit history as a timeline, and the raw XML behind a <details>.
 *        Shown with or without EXIF.
 *     6. All tags: every EXIF tag in a table, folded away by default
 *        inside a native <details> element ("Show all 42 tags").
 *   If the photo had no EXIF at all, parts 1, 2, 3, 5 and 6 become one short note.
 *   Under "Camera or phone" in part 1: the phone lookup (`device`), which
 *   phone the make/model is, when it came out and its newest software. It
 *   comes from Google Gemini's own knowledge (only the make/model TEXT was
 *   sent), so it is labelled as AI knowledge that can be out of date.
 *
 * SAFETY:
 *   Every value here was written by whoever made the file, so it is
 *   untrusted. React shows it as plain text (it escapes it), so even a tag
 *   containing <script> can never run. The map link is built only from the
 *   two GPS NUMBERS, never from tag text. The phone lookup's text comes
 *   from an AI and is treated the same way: plain text only.
 *
 *   No state or browser actions, so it needs no "use client".
 */

import type { ReactNode } from "react";

import type {
  C2paResult,
  DeviceInfo,
  FileStructureResult,
  IccResult,
  IptcResult,
  JpegCommentResult,
  MakerNotesResult,
  MetadataResult,
  ServiceTracesResult,
  XmpResult,
} from "@/types/api";

import { deviceName } from "@/lib/format";
import ContentCredentialsBox from "./ContentCredentialsBox";

/** One row of the key facts: a label and its value (or "Not recorded"),
 *  and anything extra to show under the value. */
function Fact({ label, value, children }: { label: string; value: string | null; children?: ReactNode }) {
  return (
    <div className="border-t border-line py-3">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className={`mt-0.5 break-words font-medium ${value ? "text-ink" : "text-muted"}`}>
        {value ?? "Not recorded"}
      </dd>
      {children && <dd>{children}</dd>}
    </div>
  );
}

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

/** "2018" / "2018-07" / "2018-07-10" -> "2018" / "July 2018" / "10 July 2018".
 *  Done by hand (no Date) so no time zone can shift the day. */
function launchText(date: string): string {
  const [year, month, day] = date.split("-");
  const name = month ? MONTHS[Number(month) - 1] : undefined;
  if (!name) return year;
  return day ? `${Number(day)} ${name} ${year}` : `${name} ${year}`;
}

/**
 * The phone lookup under "Camera or phone". Shows the answer when found, a
 * short line when the AI did not know it or the lookup could not run, and
 * nothing when there was nothing to look up or it is switched off.
 */
function DeviceAnswer({ device }: { device: DeviceInfo | null | undefined }) {
  if (!device || device.status === "skipped" || device.status === "disabled") return null;

  if (device.status !== "found") {
    const text =
      device.status === "unknown"
        ? "The AI does not know this model."
        : (device.reason ?? "The phone lookup is not available right now.");
    return <p className="mt-1.5 text-sm text-muted">{text}</p>;
  }

  const facts = [
    device.launch_date ? `Launched ${launchText(device.launch_date)}` : null,
    device.latest_software ? `Latest software: ${device.latest_software}` : null,
  ].filter(Boolean);

  return (
    <div className="mt-2 rounded-md border border-line bg-paper px-3.5 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-semibold text-ink">{device.device_name}</span>
        <span className="rounded-sm bg-iris-soft px-1.5 py-0.5 text-xs font-semibold text-iris">AI knowledge</span>
        {device.confidence && (
          <span className="rounded-sm border border-line px-1.5 py-0.5 text-xs text-muted">
            {device.confidence} confidence
          </span>
        )}
      </div>
      {facts.length > 0 && <p className="mt-1 text-sm text-ink">{facts.join(" · ")}</p>}
      <p className="mt-1.5 text-xs leading-relaxed text-muted">
        {device.note} Only the make and model were sent to Google Gemini, never the photo.
      </p>
    </div>
  );
}

/**
 * The File group as rows: [label, value, short note]. Only rows that apply
 * to this format are listed (a PNG has no sub-sampling, a JPEG no colour type).
 * The note says, in one line, why a value can matter.
 */
function fileRows(file: FileStructureResult): [string, string, string | null][] {
  const rows: [string, string, string | null][] = [];
  if (file.image_width && file.image_height) {
    rows.push(["Size in the header", `${file.image_width} × ${file.image_height} px`, "Should match the size in EXIF."]);
  }
  if (file.encoding_process) {
    rows.push([
      "Encoding",
      file.encoding_process,
      file.progressive ? "Usually written by editors or websites, not cameras." : "What phones and cameras write.",
    ]);
  }
  if (file.ycbcr_subsampling) {
    rows.push(["Colour sub-sampling", file.ycbcr_subsampling, "Phones almost always use 4:2:0."]);
  }
  if (file.bits_per_sample !== null) rows.push(["Bits per sample", String(file.bits_per_sample), null]);
  if (file.color_components !== null) rows.push(["Colour components", String(file.color_components), null]);
  if (file.bit_depth !== null) rows.push(["Bit depth", String(file.bit_depth), null]);
  if (file.color_type) rows.push(["Colour type", file.color_type, null]);
  if (file.interlaced !== null) rows.push(["Interlaced", file.interlaced ? "Yes" : "No", null]);
  return rows;
}

/** A titled group of [label, value, note] rows in two columns. Used by the
 *  Composite, File, IPTC and colour profile groups so all look the same.
 *  `intro`: an optional short explanation under the title. */
function DetailGroup({
  title,
  aside,
  rows,
  intro,
}: {
  title: string;
  aside: string;
  rows: [string, string, string | null][];
  intro?: ReactNode;
}) {
  if (rows.length === 0 && !intro) return null;
  return (
    <div className="mt-6 border-t border-line pt-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-semibold text-ink">{title}</h3>
        <p className="text-sm text-muted">{aside}</p>
      </div>
      {intro}
      <dl className="mt-2 grid gap-x-10 md:grid-cols-2">
        {rows.map(([label, value, note]) => (
          <div key={label} className="border-t border-line py-3 first:border-t-0 md:[&:nth-child(2)]:border-t-0">
            <dt className="text-sm text-muted">{label}</dt>
            <dd className="mt-0.5 break-words font-mono text-sm text-ink">{value}</dd>
            {note && <dd className="mt-1 text-sm text-muted">{note}</dd>}
          </div>
        ))}
      </dl>
    </div>
  );
}

/**
 * A one-line note for some composite values, saying what the number means.
 * Light Value is turned into a plain description of the scene brightness,
 * so a reader can compare it with what the picture shows.
 */
function compositeNote(name: string, value: string): string | null {
  if (name === "Light Value") {
    const lv = Number(value);
    if (!Number.isFinite(lv)) return null;
    const scene =
      lv >= 12 ? "bright daylight" : lv >= 9 ? "daylight in shade or overcast" : lv >= 5 ? "indoors" : lv >= 2 ? "dim light" : "night";
    return `Scene brightness: about ${scene}. Should match what the picture shows.`;
  }
  if (name === "Scale Factor To 35 mm Equivalent") return "Phone cameras are usually about 4 to 7.";
  if (name === "Date/Time Original") return "Taken, with sub-seconds and time zone.";
  if (name === "Hyperfocal Distance") return "Focused here, everything from half this distance to the horizon is sharp.";
  return null;
}

/** Part 3: values worked out from several tags (exiftool's Composite group). */
function CompositeGroup({ composite }: { composite: Record<string, string> }) {
  const rows = Object.entries(composite ?? {}).map(
    ([name, value]) => [name, value, compositeNote(name, value)] as [string, string, string | null],
  );
  return <DetailGroup title="Worked out from the tags" aside="Composite values" rows={rows} />;
}

/** Part 4: how the picture itself is stored. Hidden for formats we do not read yet. */
/** The JPEG comments as rows; the first one names the program its
 *  signature belongs to, when known. */
function commentRows(comment: JpegCommentResult | undefined): [string, string, string | null][] {
  if (!comment) return [];
  const known = comment.program
    ? `Signature of ${comment.program}${comment.quality ? `, quality ${comment.quality}` : ""}.`
    : "Free text; names no known program.";
  return comment.comments.map((text, i) => [
    comment.comments.length > 1 ? `JPEG comment ${i + 1}` : "JPEG comment",
    text,
    i === 0 ? known : null,
  ]);
}

function FileGroup({ file, comment }: { file: FileStructureResult; comment?: JpegCommentResult }) {
  if (!file?.format) return null;
  return (
    <DetailGroup
      title="How the file is stored"
      aside={`${file.format} header`}
      rows={[...fileRows(file), ...commentRows(comment)]}
    />
  );
}

/**
 * Part 5: the camera maker's private block. A summary (signature, size,
 * decoded count) in the shared layout, then the decoded values in a small
 * scrolling table, since some cameras give a hundred or more.
 */
function MakerNotesGroup({ notes }: { notes: MakerNotesResult | undefined }) {
  if (!notes?.present) return null;
  // The backend raises a MEDIUM finding when the signature's brand does not
  // fit the Make tag; mirror that next to the signature itself.
  const mismatch = notes.findings.some((f) => f.severity === "medium");
  const decoded = Object.entries(notes.tags);

  const rows: [string, string, string | null][] = [
    [
      "Signature",
      notes.signature_maker ?? "None",
      mismatch
        ? "Does not match the camera's Make tag: the metadata was probably edited."
        : notes.signature_maker
          ? "Fits the camera's Make tag."
          : "This maker stores a plain list of values with no name at the start (Canon, Samsung, most phones).",
    ],
    ["Size", `${notes.size.toLocaleString()} bytes`, null],
    [
      "Decoded values",
      String(decoded.length),
      decoded.length === 0 ? "This maker's private format cannot be decoded yet. The block itself is kept." : null,
    ],
  ];

  return (
    <>
      <DetailGroup title="Maker notes" aside="Camera maker's private data" rows={rows} />
      {decoded.length > 0 && (
        <div className="mt-3 max-h-72 overflow-auto rounded-sm border border-line">
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 bg-paper">
              <tr>
                <th scope="col" className="px-4 py-2.5 font-semibold">Value</th>
                <th scope="col" className="px-4 py-2.5 font-semibold">Reads</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {decoded.map(([name, value]) => (
                <tr key={name}>
                  <td className="whitespace-nowrap px-4 py-2 align-top text-muted">{name}</td>
                  <td className="break-all px-4 py-2 font-mono text-xs text-ink">{value}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

/** IPTC digital source type -> what the label says, and how worrying it is. */
const AI_LABELS: Record<string, { text: string; tone: "bad" | "warn" | "plain" }> = {
  trainedAlgorithmicMedia: { text: "Made by AI", tone: "bad" },
  compositeWithTrainedAlgorithmicMedia: { text: "Edited with AI (AI content mixed in)", tone: "bad" },
  algorithmicallyEnhanced: { text: "Changed by an algorithm", tone: "warn" },
  algorithmicMedia: { text: "Computer-generated", tone: "warn" },
  compositeSynthetic: { text: "Composite with synthetic parts", tone: "warn" },
  composite: { text: "Composite of several images", tone: "warn" },
  digitalCapture: { text: "Camera photo", tone: "plain" },
};

/** "2024-03-01T10:22:33+05:30" -> "2024-03-01 10:22:33 +05:30" (text only:
 *  no Date, so the time zone written in the file is kept as it is). */
function xmpDate(value: string | null): string | null {
  if (!value) return null;
  const match = value.match(/^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}(?::\d{2})?)(?:\.\d+)?(Z|[+-]\d{2}:\d{2})?$/);
  if (!match) return value;
  const zone = match[3] === "Z" ? " UTC" : match[3] ? ` ${match[3]}` : "";
  return `${match[1]} ${match[2]}${zone}`;
}

/** Part 5b: the XMP block. Hidden when the file has none. */
/** IPTC: captions and credits. Keywords as small tags, the rest as rows. */
function IptcGroup({ iptc }: { iptc: IptcResult | undefined }) {
  if (!iptc?.present) return null;
  const rows: [string, string, string | null][] = Object.entries(iptc.fields)
    .filter(([label]) => label !== "Keywords")
    .map(([label, value]) => [
      label,
      value,
      label === "Special instructions" && value.startsWith("FBMD") ? "Added by Facebook or Instagram." : null,
    ]);
  const count = Object.keys(iptc.fields).length;
  return (
    <DetailGroup
      title="IPTC (captions and credits)"
      aside={`${count} field${count === 1 ? "" : "s"}`}
      rows={rows}
      intro={
        <>
          <p className="mt-1 max-w-[70ch] text-sm leading-relaxed text-muted">
            The block news agencies, photographers and photo libraries fill in. Anyone can write or change it, so
            it shows who <em>claims</em> the photo, not who took it.
          </p>
          {iptc.keywords.length > 0 && (
            <ul aria-label="Keywords" className="mt-3 flex flex-wrap gap-1.5">
              {iptc.keywords.map((word, i) => (
                <li key={`${word}-${i}`} className="rounded-sm border border-line bg-paper px-2 py-0.5 text-sm text-ink">
                  {word}
                </li>
              ))}
            </ul>
          )}
        </>
      }
    />
  );
}

/** The ICC colour profile: its name, who made it and when. */
function ColourProfileGroup({ icc }: { icc: IccResult | undefined }) {
  if (!icc?.present) return null;
  const aside = `${icc.size.toLocaleString()} bytes`;
  if (!icc.readable) {
    return (
      <DetailGroup
        title="Colour profile"
        aside={aside}
        rows={[]}
        intro={
          <p className="mt-2 text-sm leading-relaxed text-muted">
            The file has an ICC colour profile, but it is broken or too large, so it was not read.
          </p>
        }
      />
    );
  }
  const rows: [string, string, string | null][] = [];
  const add = (name: string, value: string | null, note: string | null = null) => {
    if (value) rows.push([name, value, note]);
  };
  add("Name", icc.description ?? "Unnamed");
  add("Made by", icc.made_by, "Who created the profile, from its header.");
  add("Copyright", icc.copyright);
  add("Made on", icc.created);
  add("For device", [icc.device_maker, icc.device_model].filter(Boolean).join(" ") || null);
  add("Type", icc.device_class);
  add("Colours", icc.color_space);
  add("ICC version", icc.version);
  add("Colour engine", icc.cmm);
  return (
    <DetailGroup
      title="Colour profile"
      aside={`ICC · ${aside}`}
      rows={rows}
      intro={
        <p className="mt-1 max-w-[70ch] text-sm leading-relaxed text-muted">
          Tells screens how to show the colours. Cameras, phones and editors each embed their own, so it hints at
          which of them saved the picture last.
        </p>
      }
    />
  );
}

/** "Shared through WhatsApp": the marks a chat or social app left (file
 *  name, Meta's FBMD note, app sizes). Nothing found = no box at all. */
function ServiceBox({ service }: { service: ServiceTracesResult | null | undefined }) {
  if (!service || service.clues.length === 0) return null;
  const sure = service.service !== null;
  const title = sure
    ? `Shared through ${service.service}`
    : `Possibly shared through ${service.possible.join(" or ")}`;

  return (
    <div className={`mt-4 rounded-md border px-4 py-3 text-sm leading-relaxed ${sure ? "border-iris/40 bg-iris-soft" : "border-line bg-paper"}`}>
      <p className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <span className="font-semibold text-ink">{title}</span>
        {service.saved_on && <span className="text-muted">Saved by the app on {service.saved_on}</span>}
      </p>
      <ul className="mt-2 space-y-1.5">
        {service.clues.map((clue) => (
          <li key={`${clue.kind}-${clue.service}`} className="flex gap-2.5">
            <span
              className={`mt-0.5 h-fit shrink-0 rounded-sm px-1.5 py-px text-xs font-semibold ${
                clue.strength === "strong" ? "bg-iris text-white" : "border border-line text-muted"
              }`}
            >
              {clue.strength === "strong" ? "Strong" : "Weak"}
            </span>
            <span className="text-ink">{clue.text}</span>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-muted">
        These apps remove most metadata and save the photo again, which hides many editing traces, so &ldquo;No signs
        found&rdquo; means less for this photo. A file name can be changed by anyone.
      </p>
    </div>
  );
}

function XmpGroup({ xmp }: { xmp: XmpResult | undefined }) {
  if (!xmp?.present) return null;

  const aside = `${xmp.size.toLocaleString()} bytes${xmp.extended ? " · includes extended XMP" : ""}`;
  if (!xmp.readable) {
    return (
      <div className="mt-6 border-t border-line pt-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="font-semibold text-ink">XMP data</h3>
          <p className="text-sm text-muted">{aside}</p>
        </div>
        <p className="mt-2 text-sm leading-relaxed text-muted">
          The file has an XMP block, but it is broken, too large or uses XML features we refuse for safety, so it
          was not read.
        </p>
      </div>
    );
  }

  const label = xmp.ai_source ? AI_LABELS[xmp.ai_source] : undefined;
  const derived = Object.entries(xmp.derived_from).map(([k, v]) => `${k}: ${v}`).join(" · ");
  const rows: [string, string, string | null][] = [];
  const add = (name: string, value: string | null | undefined, note: string | null = null) => {
    if (value) rows.push([name, value, note]);
  };
  add("Created with", xmp.creator_tool);
  add("Created", xmpDate(xmp.create_date));
  add("Modified", xmpDate(xmp.modify_date));
  add("Metadata changed", xmpDate(xmp.metadata_date));
  add("Document ID", xmp.document_id, "This file's own ID, kept when it is saved again.");
  add(
    "Original document ID",
    xmp.original_document_id,
    xmp.original_document_id && xmp.original_document_id !== xmp.document_id
      ? "Differs from the document ID: this file was saved from another one."
      : null,
  );
  add("Saved from", derived || null, "The file this one was exported or copied from.");
  add("Author", xmp.creators.join(", ") || null);
  add("Rights", xmp.rights);
  add("Description", xmp.description);
  add("Camera Raw / Lightroom", xmp.camera_raw ? "Settings stored" : null, "Colours and exposure were adjusted in software.");
  add("GPS in XMP", xmp.has_gps ? "Yes" : null, "Removing the EXIF location alone would not hide it.");
  add("Groups used", xmp.namespaces.join(", ") || null);

  return (
    <>
      <div className="mt-6 border-t border-line pt-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="font-semibold text-ink">XMP data</h3>
          <p className="text-sm text-muted">{aside}</p>
        </div>
        <p className="mt-1 max-w-[70ch] text-sm leading-relaxed text-muted">
          A second metadata block that editors, phones and AI tools fill in. Unlike EXIF, it can keep every save,
          not just the last one.
        </p>

        {/* The AI label, when the file carries one. */}
        {label && (
          <p
            className={`mt-4 rounded-md border px-4 py-3 text-sm leading-relaxed ${
              label.tone === "bad" ? "border-bad/40 bg-bad/5" : label.tone === "warn" ? "border-warn/40 bg-warn/5" : "border-line bg-paper"
            }`}
          >
            <span className={`font-semibold ${label.tone === "bad" ? "text-bad" : label.tone === "warn" ? "text-warn" : "text-ink"}`}>
              Content label: {label.text}.
            </span>{" "}
            <span className="text-muted">
              From the IPTC &ldquo;digital source type&rdquo; field ({xmp.ai_source}). A label can be removed, so a
              file without one is not proof of anything.
            </span>
          </p>
        )}
      </div>

      <DetailGroup title="Who made it and when" aside="XMP" rows={rows} />

      {/* Files placed or pasted in (Photoshop). */}
      {xmp.ancestors_count > 0 && (
        <div className="mt-6 border-t border-line pt-4">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h3 className="font-semibold text-bad">
              Built from {xmp.ancestors_count} other image file{xmp.ancestors_count === 1 ? "" : "s"}
            </h3>
            <p className="text-sm text-muted">photoshop:DocumentAncestors</p>
          </div>
          <p className="mt-1 max-w-[70ch] text-sm leading-relaxed text-muted">
            Photoshop recorded these documents as placed or pasted into this image. The added part may be large or
            as small as a logo.
          </p>
          <ul className="mt-2 space-y-1 font-mono text-xs text-ink">
            {xmp.ancestors.map((id) => (
              <li key={id} className="break-all">{id}</li>
            ))}
          </ul>
          {xmp.ancestors_count > xmp.ancestors.length && (
            <p className="mt-1 text-sm text-muted">and {xmp.ancestors_count - xmp.ancestors.length} more</p>
          )}
        </div>
      )}

      {/* The edit history as a timeline. */}
      {(xmp.history.length > 0 || xmp.photoshop_history) && (
        <div className="mt-6 border-t border-line pt-4">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h3 className="font-semibold text-ink">Edit history</h3>
            <p className="text-sm text-muted">
              {xmp.history_count > xmp.history.length
                ? `First ${xmp.history.length} of ${xmp.history_count} steps`
                : `${xmp.history_count} step${xmp.history_count === 1 ? "" : "s"}`}
            </p>
          </div>
          {xmp.history.length > 0 && (
            <ol className="mt-3 space-y-0 border-l-2 border-line pl-5">
              {xmp.history.map((event, index) => (
                <li key={index} className="relative pb-4 last:pb-0">
                  <span aria-hidden className="absolute -left-[27px] top-1.5 size-3 rounded-full border-2 border-surface bg-iris" />
                  <p className="text-sm">
                    <span className="font-semibold capitalize text-ink">{event.action ?? "Step"}</span>
                    {event.when && <span className="ml-2 font-mono text-xs text-muted">{xmpDate(event.when)}</span>}
                  </p>
                  {event.software && <p className="text-sm text-ink">{event.software}</p>}
                  {(event.changed || event.parameters) && (
                    <p className="text-xs text-muted">
                      {[event.parameters, event.changed && `changed ${event.changed === "/" ? "the whole image" : event.changed}`]
                        .filter(Boolean)
                        .join(" · ")}
                    </p>
                  )}
                </li>
              ))}
            </ol>
          )}
          {xmp.photoshop_history && (
            <p className="mt-3 break-words rounded-sm bg-paper px-3 py-2 font-mono text-xs text-ink">
              {xmp.photoshop_history}
            </p>
          )}
        </div>
      )}

      {/* The raw XML, folded away. */}
      {xmp.packet && (
        <details className="group mt-6 border-t border-line pt-4">
          <summary className="flex cursor-pointer list-none items-center gap-2 font-semibold text-ink hover:text-iris">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden className="transition-transform group-open:rotate-90">
              <path d="M9 6l6 6-6 6" />
            </svg>
            Show raw XMP
          </summary>
          <pre className="mt-4 max-h-96 overflow-auto whitespace-pre-wrap break-all rounded-sm border border-line bg-paper p-4 font-mono text-xs text-ink">
            {xmp.packet}
          </pre>
        </details>
      )}
    </>
  );
}

export default function MetadataPanel({
  metadata,
  device: lookup,
  service,
  c2pa,
}: {
  metadata: MetadataResult;
  device?: DeviceInfo | null;
  service?: ServiceTracesResult | null;
  c2pa?: C2paResult | null;
}) {
  const tagEntries = Object.entries(metadata.tags);
  const device =
    deviceName(metadata.camera_make, metadata.camera_model) || null;

  return (
    <section aria-labelledby="metadata-heading" className="rounded-md border border-line bg-surface p-6 sm:p-8">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="metadata-heading" className="font-display text-2xl font-extrabold tracking-[-0.02em]">
          Metadata
        </h2>
        <p className="text-sm text-muted">
          {metadata.has_exif ? `${tagEntries.length} tags found in the file` : "No EXIF data in this file"}
        </p>
      </div>

      {!metadata.has_exif ? (
        <p className="mt-4 max-w-[60ch] leading-relaxed text-muted">
          This image carries no camera metadata. Social media apps and messengers remove it automatically, but it
          can also be removed on purpose to hide where a photo came from.
        </p>
      ) : null}

      {/* Which app it passed through, first: it explains missing metadata. */}
      <ServiceBox service={service} />

      {/* Content Credentials: signed, so shown before the unsigned metadata. */}
      <ContentCredentialsBox c2pa={c2pa} />

      {/* The File group needs no EXIF, so it shows in both cases. Placed
          before the key facts when there is no EXIF, after them otherwise. */}
      {!metadata.has_exif && <FileGroup file={metadata.file} comment={metadata.comment} />}
      {!metadata.has_exif && <XmpGroup xmp={metadata.xmp} />}
      {!metadata.has_exif && <IptcGroup iptc={metadata.iptc} />}
      {!metadata.has_exif && <ColourProfileGroup icc={metadata.icc} />}

      {metadata.has_exif && (
        <>
          {/* ================= 1 + 2. Key facts and location ================= */}
          <div className="mt-4 grid gap-x-10 md:grid-cols-2">
            <dl>
              <Fact label="Camera or phone" value={device}>
                <DeviceAnswer device={lookup} />
              </Fact>
              <Fact label="Software" value={metadata.software} />
              <Fact label="Taken" value={metadata.taken_at} />
              <Fact label="Last saved" value={metadata.modified_at} />
            </dl>

            <div className="border-t border-line py-3">
              <p className="text-sm text-muted">Location</p>
              {metadata.gps ? (
                <>
                  <p className="mt-0.5 font-mono text-sm text-ink">
                    {metadata.gps.latitude}, {metadata.gps.longitude}
                  </p>
                  <a
                    // Built from numbers only. rel="noopener noreferrer": the map
                    // site gets no link back to this page and no referrer.
                    href={`https://www.openstreetmap.org/?mlat=${metadata.gps.latitude}&mlon=${metadata.gps.longitude}#map=16/${metadata.gps.latitude}/${metadata.gps.longitude}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="mt-3 inline-flex items-center gap-2 rounded-md border border-line px-3.5 py-2 text-sm font-semibold text-iris transition-colors hover:border-iris"
                  >
                    {/* map pin */}
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                      <path d="M12 21s7-6.2 7-11.5a7 7 0 0 0-14 0C5 14.8 12 21 12 21Z" />
                      <circle cx="12" cy="9.5" r="2.5" />
                    </svg>
                    Open in map
                    <span className="sr-only">(opens OpenStreetMap in a new tab)</span>
                  </a>
                  <p className="mt-3 text-sm leading-relaxed text-muted">
                    Anyone with this file can see where it was taken.
                  </p>
                </>
              ) : (
                <p className="mt-0.5 font-medium text-muted">Not recorded</p>
              )}
            </div>
          </div>

          {/* ================= 3. Worked out from the tags ================= */}
          <CompositeGroup composite={metadata.composite} />

          {/* ================= 4. How the file is stored ================= */}
          <FileGroup file={metadata.file} comment={metadata.comment} />

          {/* ================= 5. Maker notes ================= */}
          <MakerNotesGroup notes={metadata.maker_notes} />

          {/* ================= 5b. XMP ================= */}
          <XmpGroup xmp={metadata.xmp} />

          {/* ================= 5c. IPTC and colour profile ================= */}
          <IptcGroup iptc={metadata.iptc} />
          <ColourProfileGroup icc={metadata.icc} />

          {/* ================= 6. All tags ================= */}
          {/* <details> is the browser's own open/close box: keyboard and
              screen-reader friendly with no extra code. */}
          <details className="group mt-6 border-t border-line pt-4">
            <summary className="flex cursor-pointer list-none items-center gap-2 font-semibold text-ink hover:text-iris">
              {/* chevron turns when open */}
              <svg
                width="16"
                height="16"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden
                className="transition-transform group-open:rotate-90"
              >
                <path d="M9 6l6 6-6 6" />
              </svg>
              Show all {tagEntries.length} tags
            </summary>

            <div className="mt-4 max-h-96 overflow-auto rounded-sm border border-line">
              <table className="w-full text-left text-sm">
                <thead className="sticky top-0 bg-paper">
                  <tr>
                    <th scope="col" className="px-4 py-2.5 font-semibold">Tag</th>
                    <th scope="col" className="px-4 py-2.5 font-semibold">Value</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {tagEntries.map(([name, value]) => (
                    <tr key={name}>
                      <td className="whitespace-nowrap px-4 py-2 align-top text-muted">{name}</td>
                      {/* Monospace: raw values, read exactly as stored. */}
                      <td className="break-all px-4 py-2 font-mono text-xs text-ink">{value}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
    </section>
  );
}
