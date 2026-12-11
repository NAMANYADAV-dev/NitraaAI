"use client";
/**
 * UploadDropzone.tsx  -  the drag-and-drop area where the user picks an image.
 *
 * WHAT IT DOES:
 *   Shows a drop area with corner crop marks (like a photo being framed).
 *   The user can drop an image on it OR click it to open the file picker.
 *   When one valid image is chosen, it calls `onFile(file)`.
 *   It does NOT upload anything itself: the page decides what to do with the
 *   file. This keeps the component reusable. The page puts it inside a
 *   <LightTable>, so the rulers come from there.
 *
 * WHY "use client" IS AT THE TOP:
 *   In Next.js, components run on the server by default. Dragging, clicking
 *   and state need the BROWSER, so this line marks it as a client component.
 *
 * IMPORTANT ABOUT THE CHECKS HERE:
 *   The type and size checks below are only for a FRIENDLY experience (instant
 *   feedback, no wasted upload). They are NOT security: anyone can skip them.
 *   The real security gate is in the backend (core/file_validation.py).
 */

import { useDropzone, type FileRejection } from "react-dropzone";

import Specimen from "@/components/home/Specimen";

/** Same limit as the backend default (MAX_UPLOAD_MB=25). */
const MAX_SIZE_MB = 25;
const MAX_SIZE_BYTES = MAX_SIZE_MB * 1024 * 1024;

/** Image types the backend accepts. Key = MIME type, value = file extensions. */
const ACCEPTED_TYPES = {
  "image/jpeg": [".jpg", ".jpeg"],
  "image/png": [".png"],
  "image/webp": [".webp"],
  "image/gif": [".gif"],
  "image/tiff": [".tif", ".tiff"],
  "image/bmp": [".bmp"],
  // iPhone photos. Browsers often give HEIC files no type at all; the
  // backend checks the real type from the bytes anyway.
  "image/heic": [".heic", ".hif"],
  "image/heif": [".heif"],
};

interface UploadDropzoneProps {
  /** Called once with the chosen image. */
  onFile: (file: File) => void;
  /** Turn the area off, e.g. while an analysis is running. */
  disabled?: boolean;
  /** id for the hidden file input, so a button elsewhere (the hero's
   *  "Choose an image") can open the same file picker. */
  inputId?: string;
}

/** Turn react-dropzone's rejection into one plain sentence. */
function describeRejection(rejection: FileRejection): string {
  const code = rejection.errors[0]?.code;
  if (code === "file-too-large") return `That file is too large. The maximum is ${MAX_SIZE_MB} MB.`;
  if (code === "file-invalid-type") return "That file type is not supported. Use JPEG, PNG, WebP, GIF, TIFF or BMP.";
  if (code === "too-many-files") return "Choose one image at a time.";
  return "That file could not be used. Try another image.";
}

/** One corner crop mark: two edges of a square, placed in a corner. */
function CropMark({ corner }: { corner: "tl" | "tr" | "bl" | "br" }) {
  const position = {
    tl: "left-4 top-4 border-l-2 border-t-2",
    tr: "right-4 top-4 border-r-2 border-t-2",
    bl: "bottom-4 left-4 border-b-2 border-l-2",
    br: "bottom-4 right-4 border-b-2 border-r-2",
  }[corner];
  return <span aria-hidden className={`absolute size-5 border-ink/60 ${position}`} />;
}

export default function UploadDropzone({ onFile, disabled = false, inputId }: UploadDropzoneProps) {
  // `useDropzone` does the hard work (drag events, hidden file input,
  // keyboard support) and gives back ready-made props and status flags.
  const { getRootProps, getInputProps, isDragActive, fileRejections } = useDropzone({
    accept: ACCEPTED_TYPES,
    maxSize: MAX_SIZE_BYTES,
    multiple: false, // one image at a time
    disabled,
    onDropAccepted: (files) => onFile(files[0]),
  });

  // Show the newest problem (if any) under the area.
  const errorMessage = fileRejections.length > 0 ? describeRejection(fileRejections[0]) : null;

  return (
    <div>
      {/* getRootProps(): makes this div clickable, droppable and keyboard-focusable. */}
      <div
        {...getRootProps()}
        className={[
          "relative flex min-h-[26rem] flex-col items-center justify-center gap-2 px-8 py-12 text-center",
          "transition-colors",
          disabled ? "cursor-not-allowed opacity-50" : "cursor-pointer",
          isDragActive ? "bg-iris-soft" : "hover:bg-iris-soft/60",
        ].join(" ")}
      >
        {/* getInputProps(): the hidden <input type="file"> that opens the picker. */}
        <input {...getInputProps({ id: inputId })} aria-label="Choose an image to analyse" />

        <CropMark corner="tl" />
        <CropMark corner="tr" />
        <CropMark corner="bl" />
        <CropMark corner="br" />

        {/* A sample marked-up print: shows what you will get back. */}
        <div className="mb-6">
          <Specimen />
        </div>

        <p className="font-display text-2xl font-bold tracking-tight">
          {isDragActive ? "Drop it on the table" : "Drop an image here"}
        </p>
        <p className="text-sm text-muted">
          or <span className="font-semibold text-iris underline underline-offset-4">choose a file</span> from your
          device
        </p>
        <p className="mt-3 text-xs text-muted">JPEG, PNG, WebP, GIF, TIFF or BMP, up to {MAX_SIZE_MB} MB</p>
      </div>

      {/* role="alert" makes screen readers announce the message immediately. */}
      {errorMessage && (
        <p role="alert" className="border-t border-line px-4 py-3 text-sm font-medium text-bad">
          {errorMessage}
        </p>
      )}
    </div>
  );
}
