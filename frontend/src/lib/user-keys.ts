/**
 * user-keys.ts  -  "bring your own key": the visitor's own API keys, kept
 * ONLY in their own browser.
 *
 * WHAT IT DOES:
 *   Keeps up to three keys (OpenAI, Gemini, VirusTotal) and adds them as
 *   headers to the API calls that need them:
 *
 *     X-OpenAI-Key      "Ask AI where this is" (and whether the button shows)
 *     X-Gemini-Key      every analysis (the phone jobs)
 *     X-VirusTotal-Key  "Check on VirusTotal" (and whether the button shows)
 *
 *   Each call sends ONLY the key it needs (`keyHeaders(["openai"])`), never
 *   all three, so a key goes to our server only when it is about to be used.
 *
 * WHERE THE KEYS LIVE:
 *   - By default in sessionStorage: this tab only, gone when it is closed.
 *   - With "Remember on this device" ticked: in localStorage, until cleared.
 *   Never in a cookie (cookies are sent everywhere by themselves), never in
 *   a URL, never on our server: the backend uses a key for one request and
 *   forgets it (backend/app/core/user_keys.py).
 *
 * HONEST LIMIT: anything in the browser can be read by a script running on
 * this page. Our Content-Security-Policy lets the page load scripts only
 * from our own site, but on a shared computer, do not tick "Remember".
 */

export type KeyProvider = "openai" | "gemini" | "virustotal";

export type UserKeys = Partial<Record<KeyProvider, string>>;

export const PROVIDERS: KeyProvider[] = ["openai", "gemini", "virustotal"];

export const HEADER: Record<KeyProvider, string> = {
  openai: "X-OpenAI-Key",
  gemini: "X-Gemini-Key",
  virustotal: "X-VirusTotal-Key",
};

/** The same shape the backend accepts (KEY_SHAPE in core/user_keys.py). */
const KEY_SHAPE = /^[A-Za-z0-9._-]{16,256}$/;

const STORE_NAME = "netraai-keys-v1";
const CHANGED = "netraai-keys-changed";

export function looksLikeKey(value: string): boolean {
  return KEY_SHAPE.test(value.trim());
}

function stores(): { session: Storage; local: Storage } | null {
  if (typeof window === "undefined") return null; // server rendering: no keys
  try {
    return { session: window.sessionStorage, local: window.localStorage };
  } catch {
    return null; // storage blocked (some private modes)
  }
}

/** Only well-shaped keys of known providers survive reading. */
function parse(text: string | null): UserKeys {
  if (!text) return {};
  try {
    const raw: unknown = JSON.parse(text);
    if (!raw || typeof raw !== "object") return {};
    const keys: UserKeys = {};
    for (const provider of PROVIDERS) {
      const value = (raw as Record<string, unknown>)[provider];
      if (typeof value === "string" && looksLikeKey(value)) keys[provider] = value.trim();
    }
    return keys;
  } catch {
    return {};
  }
}

/** The saved keys, and whether they are remembered on this device. */
export function loadKeys(): { keys: UserKeys; remember: boolean } {
  const s = stores();
  if (!s) return { keys: {}, remember: false };
  const session = parse(s.session.getItem(STORE_NAME));
  if (Object.keys(session).length) return { keys: session, remember: false };
  const local = parse(s.local.getItem(STORE_NAME));
  return { keys: local, remember: Object.keys(local).length > 0 };
}

/**
 * Save the keys in ONE place (this tab, or this device) and remove them
 * from the other. Empty or badly shaped keys are dropped.
 */
export function saveKeys(keys: UserKeys, remember: boolean): void {
  const s = stores();
  if (!s) return;
  const clean: UserKeys = {};
  for (const provider of PROVIDERS) {
    const value = keys[provider]?.trim();
    if (value && looksLikeKey(value)) clean[provider] = value;
  }
  const [keep, other] = remember ? [s.local, s.session] : [s.session, s.local];
  other.removeItem(STORE_NAME);
  if (Object.keys(clean).length) keep.setItem(STORE_NAME, JSON.stringify(clean));
  else keep.removeItem(STORE_NAME);
  window.dispatchEvent(new Event(CHANGED));
}

/** Forget every key, in both places. */
export function clearKeys(): void {
  const s = stores();
  if (!s) return;
  s.session.removeItem(STORE_NAME);
  s.local.removeItem(STORE_NAME);
  window.dispatchEvent(new Event(CHANGED));
}

/** Which providers have a key saved (for "your own key" labels). */
export function savedProviders(): KeyProvider[] {
  const { keys } = loadKeys();
  return PROVIDERS.filter((provider) => keys[provider]);
}

/** The headers for one API call: only the keys it needs. */
export function keyHeaders(needed: KeyProvider[]): Record<string, string> {
  const { keys } = loadKeys();
  const headers: Record<string, string> = {};
  for (const provider of needed) {
    const key = keys[provider];
    if (key) headers[HEADER[provider]] = key;
  }
  return headers;
}

/**
 * Run `callback` whenever the keys change: in this tab (saveKeys /
 * clearKeys) or in another tab (remembered keys). Returns "stop listening".
 */
export function onKeysChange(callback: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const onStorage = (event: StorageEvent) => {
    if (event.key === null || event.key === STORE_NAME) callback();
  };
  window.addEventListener(CHANGED, callback);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(CHANGED, callback);
    window.removeEventListener("storage", onStorage);
  };
}
