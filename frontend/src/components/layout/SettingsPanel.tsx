"use client";
/**
 * SettingsPanel.tsx  -  "Your own API keys" (bring your own key).
 *
 * WHAT IT DOES:
 *   A dialog, opened from the navbar's Settings button, where a visitor can
 *   paste their OWN keys:
 *     OpenAI      "Ask AI where this is"
 *     Gemini      the phone facts and the security-issue summary
 *     VirusTotal  "Check on VirusTotal"
 *   Each box has Show / Hide and a Test button (POST /api/keys/test: the
 *   server asks the service one small question and keeps nothing). Save puts
 *   the keys in this tab only, or on this device with "Remember" ticked
 *   (lib/user-keys.ts). Clear all forgets them everywhere.
 *
 *   The site works fully without any key; keys only add the extras, and the
 *   visitor pays the service for their own use.
 *
 * WHY a native <dialog> with showModal(): the browser itself keeps keyboard
 * focus inside, closes it on Escape, and hides the page behind it from
 * screen readers.
 */

import { useEffect, useRef, useState } from "react";

import { ApiRequestError, testKey, type KeyTestResult } from "@/lib/api-client";
import {
  clearKeys,
  loadKeys,
  looksLikeKey,
  PROVIDERS,
  saveKeys,
  type KeyProvider,
  type UserKeys,
} from "@/lib/user-keys";

const INFO: Record<KeyProvider, { name: string; unlocks: string; sends: string; getAt: string; getLabel: string }> = {
  openai: {
    name: "OpenAI",
    unlocks: "Unlocks “Ask AI where this is” on the Location tab.",
    sends: "When you press that button, a small copy of the photo (metadata removed) and the text read from it go to OpenAI.",
    getAt: "https://platform.openai.com/api-keys",
    getLabel: "platform.openai.com",
  },
  gemini: {
    name: "Gemini",
    unlocks: "Used for the phone facts and the plain-language summary of security issues on the Device tab.",
    sends: "Only the phone's make and model text and the official facts we found go to Google, never the photo.",
    getAt: "https://aistudio.google.com/app/apikey",
    getLabel: "aistudio.google.com",
  },
  virustotal: {
    name: "VirusTotal",
    unlocks: "Unlocks “Check on VirusTotal” on the Hashes tab.",
    sends: "Only the file's SHA-256 fingerprint goes to VirusTotal, never the file. The free key allows 4 checks a minute.",
    getAt: "https://www.virustotal.com/gui/my-apikey",
    getLabel: "virustotal.com",
  },
};

type TestState = { busy: true } | { busy: false; result: KeyTestResult } | { busy: false; error: string } | null;

const TONE: Record<KeyTestResult["status"], string> = {
  ok: "text-ok",
  refused: "text-bad",
  limit: "text-warn",
  unavailable: "text-warn",
  missing: "text-bad",
};

const button = "rounded-md border px-3 py-1.5 text-sm font-semibold transition-colors disabled:opacity-50";
const plain = "border-line text-ink hover:border-iris";
const main = "border-iris bg-iris text-white hover:bg-iris/90";

export default function SettingsPanel({ open, onClose }: { open: boolean; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [keys, setKeys] = useState<UserKeys>({});
  const [remember, setRemember] = useState(false);
  const [shown, setShown] = useState<Partial<Record<KeyProvider, boolean>>>({});
  const [tests, setTests] = useState<Partial<Record<KeyProvider, TestState>>>({});
  const [saved, setSaved] = useState(false);

  // Open / close the native dialog; load what is saved each time it opens.
  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    if (open && !element.open) {
      const now = loadKeys();
      setKeys(now.keys);
      setRemember(now.remember);
      setShown({});
      setTests({});
      setSaved(false);
      element.showModal();
    } else if (!open && element.open) {
      element.close();
    }
  }, [open]);

  const edit = (provider: KeyProvider, value: string) => {
    setKeys((now) => ({ ...now, [provider]: value }));
    setTests((now) => ({ ...now, [provider]: null }));
    setSaved(false);
  };

  const runTest = async (provider: KeyProvider) => {
    const key = keys[provider]?.trim() ?? "";
    setTests((now) => ({ ...now, [provider]: { busy: true } }));
    try {
      const result = await testKey(provider, key);
      setTests((now) => ({ ...now, [provider]: { busy: false, result } }));
    } catch (err) {
      const error = err instanceof ApiRequestError ? err.message : "The test could not run. Please try again.";
      setTests((now) => ({ ...now, [provider]: { busy: false, error } }));
    }
  };

  const save = () => {
    saveKeys(keys, remember);
    setKeys(loadKeys().keys); // what was really kept (bad keys dropped)
    setSaved(true);
  };

  const clear = () => {
    clearKeys();
    setKeys({});
    setTests({});
    setSaved(true);
  };

  const badShape = PROVIDERS.filter((p) => keys[p]?.trim() && !looksLikeKey(keys[p]!));

  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      aria-labelledby="settings-title"
      className="m-auto w-[min(40rem,calc(100vw-2rem))] rounded-lg border border-line bg-surface p-0 text-ink shadow-xl backdrop:bg-ink/40"
    >
      <div className="max-h-[85vh] overflow-y-auto px-6 py-5">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 id="settings-title" className="font-display text-xl font-bold">
              Your own API keys
            </h2>
            <p className="mt-1 text-sm text-muted">
              Optional. NetraAI works fully without them; your own key unlocks the AI and VirusTotal extras, or keeps
              them working when this site&apos;s shared limit is used up.
            </p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close settings" className={`${button} ${plain} shrink-0`}>
            ✕
          </button>
        </div>

        {/* ---- The three keys ---- */}
        <div className="mt-5 space-y-5">
          {PROVIDERS.map((provider) => {
            const info = INFO[provider];
            const value = keys[provider] ?? "";
            const test = tests[provider];
            const id = `key-${provider}`;
            return (
              <section key={provider} aria-labelledby={`${id}-label`} className="rounded-md border border-line p-4">
                <label id={`${id}-label`} htmlFor={id} className="font-display text-base font-bold">
                  {info.name} key
                </label>
                <p className="mt-1 text-sm text-ink">{info.unlocks}</p>
                <p className="mt-0.5 text-xs text-muted">
                  {info.sends} Get a key at{" "}
                  <a href={info.getAt} target="_blank" rel="noopener noreferrer" className="text-iris underline">
                    {info.getLabel} ↗
                  </a>
                  .
                </p>
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <input
                    id={id}
                    type={shown[provider] ? "text" : "password"}
                    value={value}
                    onChange={(event) => edit(provider, event.target.value)}
                    autoComplete="off"
                    spellCheck={false}
                    placeholder="Paste your key here"
                    aria-describedby={`${id}-status`}
                    className="min-w-0 flex-1 rounded-md border border-line bg-surface px-3 py-1.5 font-mono text-sm text-ink outline-none focus:border-iris"
                  />
                  <button
                    type="button"
                    onClick={() => setShown((now) => ({ ...now, [provider]: !now[provider] }))}
                    aria-pressed={!!shown[provider]}
                    className={`${button} ${plain} w-16`}
                  >
                    {shown[provider] ? "Hide" : "Show"}
                  </button>
                  <button
                    type="button"
                    onClick={() => void runTest(provider)}
                    disabled={!value.trim() || test?.busy}
                    className={`${button} ${plain} w-20`}
                  >
                    {test?.busy ? "Testing…" : "Test"}
                  </button>
                </div>
                <p id={`${id}-status`} aria-live="polite" className="mt-2 min-h-5 text-sm">
                  {value.trim() && !looksLikeKey(value) ? (
                    <span className="text-bad">This does not look like a key (letters, digits, - _ . only).</span>
                  ) : test && !test.busy ? (
                    "result" in test ? (
                      <span className={TONE[test.result.status]}>
                        {test.result.status === "ok" ? "✓ " : "✗ "}
                        {test.result.message}
                      </span>
                    ) : (
                      <span className="text-warn">{test.error}</span>
                    )
                  ) : null}
                </p>
              </section>
            );
          })}
        </div>

        {/* ---- Where they are kept ---- */}
        <label className="mt-5 flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            checked={remember}
            onChange={(event) => {
              setRemember(event.target.checked);
              setSaved(false);
            }}
            className="mt-0.5 accent-iris"
          />
          <span>
            <span className="font-semibold">Remember on this device.</span>{" "}
            <span className="text-muted">
              Off: the keys are forgotten when you close this tab. Do not tick this on a shared computer.
            </span>
          </span>
        </label>

        <div className="mt-4 rounded-md bg-iris-soft px-4 py-3 text-xs leading-relaxed text-muted">
          <p>
            <strong className="text-ink">Privacy.</strong> Your keys stay in this browser. They are sent to our server
            only with the request that uses them, used once and never stored or logged; then our server talks to the
            service for you.
          </p>
          <p className="mt-1.5">
            <strong className="text-ink">Cost.</strong> Calls made with your key are billed to your account by that
            service. An OpenAI place guess uses one small request with a picture; the others are tiny text requests.
          </p>
        </div>

        {/* ---- Actions ---- */}
        <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
          <button type="button" onClick={clear} className={`${button} ${plain}`}>
            Clear all keys
          </button>
          <div className="flex items-center gap-3">
            <span aria-live="polite" className="text-sm text-ok">
              {saved ? "Saved." : ""}
            </span>
            <button type="button" onClick={onClose} className={`${button} ${plain}`}>
              Close
            </button>
            <button type="button" onClick={save} disabled={badShape.length > 0} className={`${button} ${main}`}>
              Save
            </button>
          </div>
        </div>
      </div>
    </dialog>
  );
}
