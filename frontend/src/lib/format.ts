/**
 * format.ts  -  small helpers that turn raw values into readable text.
 */

/** 1536000 -> "1.5 MB". Easier to read than raw bytes. */
export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/**
 * The phone or camera's name from its EXIF make and model, without saying the
 * brand twice: many makers already put it in the model ("OPPO" + "OPPO Reno10
 * 5G" -> "OPPO Reno10 5G"), others do not ("Apple" + "iPhone XR" -> "Apple
 * iPhone XR"). Returns "" when the photo names neither.
 */
export function deviceName(make?: string | null, model?: string | null): string {
  const brand = make?.trim() ?? "";
  const name = model?.trim() ?? "";
  if (!brand) return name;
  if (!name) return brand;
  return name.toLowerCase().startsWith(brand.toLowerCase()) ? name : `${brand} ${name}`;
}
