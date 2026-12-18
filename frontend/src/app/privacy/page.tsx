/**
 * privacy/page.tsx  -  the Privacy page (/privacy).
 *
 * WHAT IT DOES:
 *   Says in plain words what happens to a photo and to the visitor's data:
 *   what goes where, what is kept and for how long, and what is NOT done.
 *
 * KEEP IT TRUE (this page is a promise):
 *   Every sentence must match how the code really works. When you change
 *   one of these, change this page in the SAME commit:
 *     - upload and analysis        backend/app/api/routes/analyze.py
 *     - address lookup + its cache backend/app/services/location/nominatim.py
 *     - the map (loads on click)   components/tools/LocationPanel.tsx, GpsMap.tsx
 *     - "Ask AI where this is"     backend/app/services/location/gemini.py (what is
 *                                  sent, metadata stripped, nothing kept) and its
 *                                  button in LocationPanel.tsx (off until pressed)
 *     - place photos (after a guess) backend/app/services/location/place_photos.py
 *                                  (only the AI's guessed place name / its
 *                                  estimated position rounded to ~100 m; answers
 *                                  kept in memory 1 day) and PlacePhotos.tsx
 *                                  (thumbnails load from upload.wikimedia.org
 *                                  and thumb.wikimedia.org)
 *     - place summary (after a guess) backend/app/services/location/wikipedia.py
 *                                  (only the guessed place name + city; answers
 *                                  kept in memory 1 day) and PlaceSummary.tsx;
 *                                  the GPS-vs-AI distance is worked out in the
 *                                  browser (the GPS position is not sent)
 *     - phone lookup (automatic)   backend/app/services/device/phone_lookup.py (only
 *                                  camera make + model TEXT, no picture; answers
 *                                  kept in memory 7 days per model; daily limit)
 *     - device facts (automatic)   backend/app/services/device/eol.py (downloads a
 *                                  whole product list from endoflife.date, e.g.
 *                                  every iPhone; nothing about the photo is sent;
 *                                  lists kept 1 day) and device/cves.py (only the
 *                                  OS name + version text, e.g. "iphone_os 17.2.1",
 *                                  to NVD; answers kept 1 day per version)
 *     - VirusTotal check (button)  backend/app/services/security/virustotal.py (only
 *                                  the SHA-256 text, never the file; off until
 *                                  pressed; answers kept in memory 1 hour per hash)
 *                                  and its button in HashesPanel.tsx
 *     - own API keys (Settings)    frontend lib/user-keys.ts (browser only;
 *                                  sessionStorage, localStorage if "Remember"),
 *                                  backend core/user_keys.py (one request,
 *                                  headers removed, never stored or logged)
 *                                  and api/routes/keys.py (the Test button)
 *     - Web search tab             components/tools/WebSearchPanel.tsx (clean copy
 *                                  made in the browser; the buttons only open
 *                                  outside sites, NetraAI sends them nothing)
 *     - rate limit / logs         backend/app/core/rate_limit.py, errors.py, Dockerfile
 *     - hosts                      Vercel (website), Hugging Face (backend)
 *   KEY SPLIT (owner's decision 2026-12-16): the place guess (the PHOTO)
 *   goes ONLY to OpenAI (paid key, services/openai_chat.py, store=false: by
 *   OpenAI's API data terms not used for training by default, kept up to 30
 *   days for abuse checks). Google Gemini (FREE tier: Google may use what is
 *   sent to train its models, human reviewers may read it) gets ONLY the
 *   phone jobs, text only: the phone lookup and the old-phone bug
 *   explanation (device/vuln_explain.py). Never the photo. Anything new that sends data to another service must
 *   be added here first, and LAST_UPDATED changed.
 *
 * A server component with fixed text: pre-built once, no browser code.
 */
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

export const metadata: Metadata = {
  title: "Privacy | NetraAI",
  description: "What happens to your photo on NetraAI: analysed in memory, never saved, nothing sold or tracked.",
};

const LAST_UPDATED = "17 December 2026";

const SUMMARY = [
  "Your photo is analysed in our server's memory and then thrown away. It is never written to disk or a database.",
  "No account, no cookies, no analytics, no ads, no tracking.",
  "The results exist only in your browser tab. Close or reload it and they are gone.",
  "If the photo has a GPS position, only that position, rounded to about 100 m, is sent to OpenStreetMap to find the address.",
  "The map loads from OpenStreetMap only when you press “Show map”.",
  "Your photo goes to an AI service (OpenAI) only if you press “Ask AI where this is”, and then only a smaller copy with its hidden data removed. Google’s Gemini AI never gets the photo: only the phone’s name, software version and public bug list.",
  "After an AI place guess, only the guessed place's name or estimated position goes to Wikimedia Commons for photos of that place. Your browser then loads those photos from Wikimedia.",
  "After an AI place guess, only the guessed place's name and city go to Wikipedia for a short summary of that place.",
  "If the photo names the phone or camera that took it, only that name (for example “OPPO CPH1809”) is sent to the same AI service to find when it came out. Never the photo.",
  "To check whether the phone still gets security updates, our server downloads whole public lists from endoflife.date and searches them itself, so nothing about your photo is sent.",
  "If the photo states its software version (for example iOS 17.2.1), only that version is sent to NVD, the US government's list of known security bugs. Never the photo or the phone's name.",
  "If you press “Check on VirusTotal”, only the file's fingerprint (its SHA-256, 64 letters and digits) is sent to VirusTotal. Never the photo.",
  "If you add your own API keys in Settings, they stay in your browser. Our server gets a key only with the request that uses it, uses it once and never stores or logs it.",
];

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="border-t border-line py-10">
      <h2 id={id} className="font-display text-2xl font-bold tracking-[-0.015em]">
        {title}
      </h2>
      <div className="mt-4 max-w-[68ch] space-y-4 leading-relaxed text-muted [&_strong]:font-semibold [&_strong]:text-ink">
        {children}
      </div>
    </section>
  );
}

function Outside({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className="font-medium text-iris underline underline-offset-2 hover:text-ink">
      {children}
      <span className="sr-only"> (opens in a new tab)</span>
    </a>
  );
}

export default function PrivacyPage() {
  return (
    <main className="mx-auto w-full max-w-6xl flex-1 px-6 py-16">
      <p className="font-display text-sm font-semibold uppercase tracking-[0.12em] text-iris">Privacy</p>
      <h1 className="mt-3 font-display text-4xl font-extrabold tracking-[-0.03em] sm:text-5xl">
        What happens to your photo
      </h1>
      <p className="mt-4 text-sm text-muted">Last updated {LAST_UPDATED}</p>

      {/* ---------- the short version ---------- */}
      <div className="mt-10 rounded-xl border border-line bg-surface p-6 sm:p-8">
        <h2 className="font-display text-lg font-bold">The short version</h2>
        <ul className="mt-4 space-y-3">
          {SUMMARY.map((line) => (
            <li key={line} className="flex gap-3 leading-relaxed">
              <svg aria-hidden width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" className="mt-0.5 shrink-0 text-ok">
                <path d="m5 12.5 4.5 4.5L19 7.5" />
              </svg>
              <span>{line}</span>
            </li>
          ))}
        </ul>
      </div>

      <div className="mt-6">
        <Section id="photo" title="Your photo">
          <p>
            When you choose a photo, your browser sends it over an encrypted connection (https) to our analysis
            server. The server keeps it <strong>only in memory</strong> while the checks run, sends the results back,
            and then lets it go. <strong>It is never written to disk, never put in a database, and never shared or
            sold.</strong> We do not use your photos to train anything.
          </p>
          <p>
            The results, including the pictures the checks make, are kept <strong>only in your browser tab</strong>.
            Nothing is stored on our side, so we cannot show them to anyone, and they disappear when you close or
            reload the tab.
          </p>
          <p>
            A tip: the results show everything hidden inside the file, such as its GPS position and camera details.
            Think before you share a screenshot of them.
          </p>
        </Section>

        <Section id="location" title="If the photo has a GPS position">
          <p>
            Many phones save where a photo was taken. To turn that position into an address, our server asks{" "}
            <Outside href="https://nominatim.org/">Nominatim</Outside>, OpenStreetMap&rsquo;s address service. It sends{" "}
            <strong>only the position, rounded to about 100 m</strong>. It never sends the photo, its name, or anything
            about you.
          </p>
          <p>
            So the same place is not asked twice, the server remembers that rounded position and its address{" "}
            <strong>in memory for at most one hour</strong>. This is not linked to the photo or to you, and it is gone
            when the server restarts.
          </p>
          <p>
            <strong>The map is off until you press &ldquo;Show map&rdquo;.</strong> Then your browser loads the map
            pictures directly from OpenStreetMap, which sees your IP address and the area on the map, as any website
            you visit would. The &ldquo;Open in OpenStreetMap&rdquo; link opens their website. See the{" "}
            <Outside href="https://osmfoundation.org/wiki/Privacy_Policy">OpenStreetMap privacy policy</Outside>.
          </p>
        </Section>

        <Section id="ai" title="If you press “Ask AI where this is”">
          <p>
            This button asks <Outside href="https://openai.com/">OpenAI</Outside>&rsquo;s AI to guess where the
            photo was taken. <strong>It is off until you press it</strong>, and nothing goes to OpenAI before that.
            This is the <strong>only</strong> feature that sends the picture to an AI; Google&rsquo;s Gemini AI never
            gets it.
          </p>
          <p>
            When you press it, our server sends OpenAI <strong>a smaller copy of the picture with all its hidden data
            removed</strong> (no GPS position, camera details, dates or file name), plus any text our server read in
            the picture, such as signs. OpenAI sees the request coming from our server, not from your browser or
            your IP address. We do not keep the picture or the answer; the answer goes back only to your tab.
          </p>
          <p>
            <strong>Please read this before you press it.</strong> Under{" "}
            <Outside href="https://openai.com/enterprise-privacy/">OpenAI&rsquo;s terms for its paid API</Outside>,
            OpenAI does not use what is sent to train its AI unless the site owner agrees to that (we do not), and it
            may keep it for up to 30 days to check for abuse before deleting it. Our server also asks OpenAI not to
            store the conversation. Even so, do not use the button on private photos, such as photos of people,
            documents, or the inside of a home.
          </p>
          <p>
            The answer is <strong>an AI guess, not a fact</strong>. It can be wrong or name a place that does not
            exist, especially for ordinary streets. It never changes the risk score on its own.
          </p>
        </Section>

        <Section id="place-photos" title="Photos of the guessed place">
          <p>
            When the AI has guessed a place, NetraAI shows a few photos of that place from{" "}
            <Outside href="https://commons.wikimedia.org/">Wikimedia Commons</Outside>, the free media library
            behind Wikipedia, so you can compare them with your picture. They show the place the AI named, not where
            your photo was taken.
          </p>
          <p>
            To find them, our server sends Wikimedia <strong>only the AI&rsquo;s guess</strong>: the place name and
            city, or the position the AI estimated, rounded to about 100&nbsp;m.{" "}
            <strong>Never your photo, its GPS position, its file name or anything about you.</strong> Wikimedia sees
            the request coming from our server, which identifies itself with a link to NetraAI&rsquo;s public code, as
            Wikimedia asks. Our server keeps each search&rsquo;s answer (the photo links) in memory for one day, so
            the same place is not looked up twice.
          </p>
          <p>
            <strong>Your browser then loads the small photos straight from Wikimedia</strong>{" "}
            (upload.wikimedia.org or thumb.wikimedia.org), so Wikimedia sees your IP address, as when you visit any website. Their{" "}
            <Outside href="https://foundation.wikimedia.org/wiki/Policy:Privacy_policy">privacy policy</Outside>{" "}
            applies to that. Each photo shows its author and licence, and links to its page on Wikimedia Commons.
          </p>
        </Section>

        <Section id="place-summary" title="The guessed place on Wikipedia">
          <p>
            Under an AI place guess, NetraAI shows the first lines of the{" "}
            <Outside href="https://en.wikipedia.org/">English Wikipedia</Outside> article about that place, with a
            link to the full article. To find it, our server sends Wikipedia{" "}
            <strong>only the guessed place name and city</strong>: never your photo, its GPS position or anything
            about you. Wikipedia sees the request coming from our server, which identifies itself with a link to
            NetraAI&rsquo;s public code. The answer is kept in our server&rsquo;s memory for one day.
          </p>
          <p>
            If your photo also has a GPS position, the page shows how far the AI&rsquo;s guess is from it. That
            distance is worked out <strong>in your browser</strong>; the GPS position is not sent anywhere for it.
          </p>
        </Section>

        <Section id="device" title="If the photo names the phone that took it">
          <p>
            Many photos store the make and model of the phone or camera, such as &ldquo;OPPO&rdquo; and
            &ldquo;CPH1809&rdquo;. To tell you which phone that is, when it came out and the newest software it got,
            our server <strong>automatically</strong> sends <strong>only those two short pieces of text</strong> to{" "}
            <Outside href="https://ai.google.dev/">Google&rsquo;s Gemini AI</Outside>.{" "}
            <strong>It never sends the photo</strong>, its GPS position, dates, file
            name, or anything about you, and the AI service sees the request coming from our server, not from you.
          </p>
          <p>
            So the same model is not asked twice, the server remembers each model&rsquo;s answer{" "}
            <strong>in memory for at most 7 days</strong>. This is not linked to any photo or to you, and it is gone
            when the server restarts. We use Gemini&rsquo;s free service: under{" "}
            <Outside href="https://ai.google.dev/gemini-api/terms">Google&rsquo;s terms</Outside> for it, Google may
            use what is sent, <strong>including to train its AI</strong>, and people at Google may see it. That is why
            only text about the phone goes there, never the photo.
          </p>
          <p>
            The answer comes from the AI&rsquo;s own knowledge, <strong>not checked online</strong>, so it can be out
            of date, especially for new phones. It never changes the risk score.
          </p>
        </Section>

        <Section id="device-facts" title="Security updates and known bugs of the phone">
          <p>
            The update and bug checks use <strong>no AI and no guessing</strong>: only facts from public lists. They
            also run{" "}
            <strong>automatically</strong>, and only when the photo itself names the phone or states its software
            version.
          </p>
          <p>
            <strong>Security updates.</strong> To tell you whether the phone model and its software still get security
            updates, our server downloads <strong>a whole public list</strong> from{" "}
            <Outside href="https://endoflife.date/">endoflife.date</Outside>, for example the list of every iPhone ever
            made, and searches it <strong>on our server</strong>. So endoflife.date only sees that someone asked for
            the iPhone list. <strong>Nothing about your photo is sent</strong>: not the model, not the version, not the
            photo, and the request comes from our server, not from you. A phone is matched only when the photo&rsquo;s
            model name is exactly a name on the list. Codes such as &ldquo;SM-G991B&rdquo; are not turned into names,
            so for many Samsung, OPPO and other phones the answer is &ldquo;not found&rdquo; rather than a guess.
          </p>
          <p>
            <strong>Known bugs.</strong> Some photos state the software version the phone ran, for example
            &ldquo;17.2.1&rdquo; on an iPhone. Then our server sends <strong>only that version text</strong> (such as
            &ldquo;iOS 17.2.1&rdquo;) to <Outside href="https://nvd.nist.gov/">NVD</Outside>, the US government&rsquo;s
            National Vulnerability Database run by NIST. <strong>It never sends the photo</strong>, the phone&rsquo;s
            name or anything about you, and NVD sees the request coming from our server. NVD&rsquo;s answer also shows
            which bugs are on the{" "}
            <Outside href="https://www.cisa.gov/known-exploited-vulnerabilities-catalog">CISA list of bugs used in
            real attacks</Outside>. If the photo does not state a version, nothing is sent to NVD.
          </p>
          <p>
            So the same list or version is not asked again and again, our server remembers each answer{" "}
            <strong>in memory for at most one day</strong>. This is not linked to any photo or to you, and it is gone
            when the server restarts.
          </p>
          <p>
            <strong>What the results mean.</strong> They describe the phone model or software version{" "}
            <strong>as it is today</strong>, not which updates that particular phone had installed. &ldquo;Known
            bugs&rdquo; means bugs that were found in that version and fixed in later versions.{" "}
            <strong>It does not mean the phone was hacked.</strong> For Android, the phone maker&rsquo;s monthly
            patches may have fixed some of them, and the photo does not say which. NVD adds version data to new bugs
            slowly, so the count is a minimum. None of this changes the risk score: an old phone does not make a photo
            fake.
          </p>
          <p>
            <strong>The bugs in plain words (AI).</strong> Only for an <strong>old phone</strong>, one whose security
            updates have ended or whose version has bugs used in real attacks, our server then{" "}
            <strong>automatically</strong> asks <Outside href="https://ai.google.dev/">Google&rsquo;s Gemini AI</Outside>{" "}
            to explain those bugs simply and say what to do. It sends <strong>only text</strong>: the phone&rsquo;s
            name, its software version, whether it still gets updates, and the public bug list from NVD (bug numbers,
            severity and NVD&rsquo;s own descriptions). <strong>Never the photo</strong>, its GPS position, dates, file
            name or anything about you, and Google sees the request coming from our server. The same Google terms as
            above apply. The server remembers each explanation <strong>in memory for at most 7 days</strong>, not
            linked to any photo or to you. It is marked as an AI answer: the bug list is the fact, the explanation
            can simplify or miss details, and it never changes the risk score.
          </p>
        </Section>

        <Section id="virustotal" title="If you press “Check on VirusTotal”">
          <p>
            The Hashes tab has a button that asks <Outside href="https://www.virustotal.com/">VirusTotal</Outside>, a
            service owned by Google that collects antivirus results, whether it already knows this exact file, for
            example as malware hidden in an image. <strong>It is off until you press it</strong>, and nothing goes to
            VirusTotal before that.
          </p>
          <p>
            When you press it, our server sends <strong>only the file&rsquo;s SHA-256 fingerprint</strong>: 64 letters
            and digits calculated from the file. <strong>It never sends the photo</strong>, its name, its GPS position
            or anything about you, and the photo cannot be rebuilt from the fingerprint. VirusTotal sees the request
            coming from our server, not from you. It answers only whether it has seen a file with that fingerprint and
            what antivirus programs said about it. VirusTotal may keep a record of the lookup under its own terms and
            privacy policy, which you can find on its website.
          </p>
          <p>
            So the same file is not asked twice, our server remembers each fingerprint&rsquo;s answer{" "}
            <strong>in memory for at most one hour</strong>. This is not linked to you, and it is gone when the server
            restarts.
          </p>
          <p>
            <strong>&ldquo;Not known to VirusTotal&rdquo; is normal for a personal photo</strong>: it only means nobody
            has uploaded that exact file there. It is not a sign that the file is safe or unsafe.
          </p>
        </Section>

        <Section id="your-keys" title="If you add your own API keys">
          <p>
            Settings (the gear at the top right) lets you paste your own OpenAI, Gemini or VirusTotal key. This is{" "}
            <strong>optional</strong>: NetraAI works fully without it. Your key only unlocks the same extras described
            above, or keeps them working when this site&rsquo;s shared limit is used up.
          </p>
          <p>
            <strong>Where the key is kept.</strong> Only in your browser: by default for this tab only (gone when you
            close it), or on this device until you clear it if you tick &ldquo;Remember on this device&rdquo;. Never in
            a cookie and never on our server. Anything stored in a browser can be read by a script running on the page;
            ours loads scripts only from our own site, but on a shared computer, do not tick &ldquo;Remember&rdquo;.
          </p>
          <p>
            <strong>How it is used.</strong> Your browser sends a key to our server only with the request that needs
            it (the Gemini key with an analysis, the OpenAI key with &ldquo;Ask AI where this is&rdquo;, the VirusTotal
            key with &ldquo;Check on VirusTotal&rdquo;). Our server uses it for that one call to that service and then
            forgets it: <strong>it is never stored, logged or shown to anyone</strong>. What is sent to each service
            is exactly what the sections above say; only the key is yours instead of ours.
          </p>
          <p>
            <strong>&ldquo;Test&rdquo;</strong> asks the service one small question with your key (OpenAI and Google:
            the list of models; VirusTotal: a lookup of the standard EICAR test file, which uses one of your key&rsquo;s
            requests). Calls made with your key are under <strong>your own account</strong> with that service: its
            terms and privacy policy apply, and any cost is billed to you.
          </p>
        </Section>

        <Section id="search" title="If you use the Web search tab">
          <p>
            The <strong>&ldquo;Download a clean copy&rdquo;</strong> button makes a copy of your picture without its
            hidden data (GPS position, camera details, dates and other tags). It is made{" "}
            <strong>inside your browser</strong>; nothing is sent to us or anyone else.
          </p>
          <p>
            The four search buttons only <strong>open</strong> Google Lens, Bing, Yandex or TinEye in a new tab.{" "}
            <strong>NetraAI sends them nothing</strong>: not your photo, not the results. If you then upload a photo
            there yourself, that site receives it under its own privacy policy, not ours, and may keep it. Use the clean
            copy so they do not get the photo&rsquo;s location.
          </p>
        </Section>

        <Section id="server" title="What our server sees">
          <p>
            Like every website, our server sees your IP address when your browser connects. We use it only to stop
            abuse: it counts how many photos come from one address in the last minute (20 at most). That count lives
            in memory and is dropped after about a minute.
          </p>
          <p>
            We do <strong>not</strong> keep a log of visits or uploads. If something breaks, the server writes a short
            error note with the type of problem and where in our code it happened, but{" "}
            <strong>nothing from your photo and not your IP address</strong>.
          </p>
        </Section>

        <Section id="hosts" title="Where NetraAI runs">
          <p>
            The website is hosted by <Outside href="https://vercel.com/legal/privacy-policy">Vercel</Outside> and the
            analysis server runs on <Outside href="https://huggingface.co/privacy">Hugging Face</Outside>&rsquo;s
            computers, so your photo passes through their machines while it is analysed. Your photo goes straight
            from your browser to the analysis server, not through Vercel. Like any host, both handle the network
            traffic and may keep their own technical logs, such as IP addresses, under their privacy policies.
          </p>
          <p>
            The fonts and all the code come from our own website. No outside scripts are loaded, and the
            browser is told to block any page connection except to our own analysis server.
          </p>
        </Section>

        <Section id="changes" title="If this changes">
          <p>
            If we ever add another feature that sends something to another service, it will say what is sent, anything
            that sends your photo will stay off until you choose it, and this page will be updated first.
          </p>
          <p>
            <Link href="/" className="font-medium text-iris underline underline-offset-2 hover:text-ink">
              Back to NetraAI
            </Link>
          </p>
        </Section>
      </div>
    </main>
  );
}
