// Recovering from a file that went missing in a deploy.
//
// The page is split into files that load after the first screen (spec 051).
// A deploy renames every file whose contents changed. For about a minute
// while a deploy spreads across the host's servers, a request for a new file
// can reach a server that does not have it yet. That server used to answer
// with the home page and a four-hour cache lifetime, so the browser kept "the
// home page" as that section's code for four hours and the section showed
// "Could not load".
//
// public/404.html makes the host answer a missing file with a real 404. This
// module handles the browser's side. When a file fails to load it refetches
// the page's script and style files past the HTTP cache, which replaces a bad
// copy the browser has kept (WebKit keeps even a 404 for a preloaded file),
// so that a reload, the reader's or ours, gets the real file. It reloads by
// itself only when all of these hold:
//
// - a refetch got an answer. If none did, the connection is down, and a
//   reload would swap a readable page for the browser's error page;
// - the page is young. A file failing at page load can be retried at no cost
//   to the reader; a file failing minutes in (the map, reached by scrolling)
//   would throw the reader back to the top, so there the section's own
//   message is left to stand;
// - it has not already reloaded in the last minute, so a file that is really
//   gone cannot put the page in a loop.

const KEY = "mte:recovered-at";

/** How long after one automatic reload before another is allowed. */
export const QUIET_MS = 60_000;
/** A page older than this is being read; it is not reloaded under the reader. */
export const YOUNG_PAGE_MS = 10_000;
/** A refetch that has not answered by now is given up on. */
export const REFETCH_TIMEOUT_MS = 8_000;

/** Whether an automatic reload is allowed, given when the last one in this tab was. */
export function shouldRecover(now: number, last: number | null): boolean {
  return last === null || !Number.isFinite(last) || now - last > QUIET_MS;
}

/** Whether the page may reload itself: young enough, and not just reloaded. */
export function mayReload(now: number, last: number | null, pageAgeMs: number): boolean {
  return pageAgeMs <= YOUNG_PAGE_MS && shouldRecover(now, last);
}

/** The script and style files this page has asked for, plus the one named in the error. */
export function filesToRefetch(resources: readonly string[], errorMessage: string): string[] {
  const isOurs = (url: string) => /\/assets\/[^?#]+\.(?:js|css)(?:[?#]|$)/.test(url);
  const named = /https?:\/\/\S+?\.(?:js|css)/.exec(errorMessage)?.[0];
  return [...new Set([...resources, ...(named ? [named] : [])].filter(isOurs))];
}

export function installMissingFileRecovery(): void {
  const refetched = new Set<string>();
  // Vite raises this when a lazily loaded file, or one it depends on, fails.
  // The default is left alone: the import still rejects, and the section's
  // boundary shows its message while this works.
  window.addEventListener("vite:preloadError", (event) => {
    const message = String((event as Event & { payload?: { message?: string } }).payload?.message ?? "");
    const resources = performance.getEntriesByType("resource").map((entry) => entry.name);
    // Refetch whether or not a reload is allowed: it clears a failed answer
    // the browser has kept, so the reader's own reload works. Each file once.
    const urls = filesToRefetch(resources, message).filter((url) => !refetched.has(url));
    for (const url of urls) refetched.add(url);
    const answers = Promise.allSettled(
      urls.map((url) => fetch(url, { cache: "reload", signal: AbortSignal.timeout?.(REFETCH_TIMEOUT_MS) })),
    );
    try {
      const raw = sessionStorage.getItem(KEY);
      if (!mayReload(Date.now(), raw === null ? null : Number(raw), performance.now())) return;
      sessionStorage.setItem(KEY, String(Date.now()));
    } catch {
      // No session storage means no way to stop a reload loop, so do not
      // reload; the section's "Could not load" message stands.
      return;
    }
    void answers.then((results) => {
      // No answer at all means the connection is down, not that a file is missing.
      if (!results.some((result) => result.status === "fulfilled")) return;
      try {
        // Stamped again at the reload itself: on a slow connection the refetch
        // can take long enough that the first stamp would look old.
        sessionStorage.setItem(KEY, String(Date.now()));
      } catch {
        return;
      }
      window.location.reload();
    });
  });
}
