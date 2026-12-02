/**
 * format.ts  -  small helpers that turn raw values into readable text.
 */

/** 1536000 -> "1.5 MB". Easier to read than raw bytes. */
export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
