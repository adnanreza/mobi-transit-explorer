// Recovering from a file that went missing in a deploy.
//
// The page is split into files that load after the first screen (spec 051).
// Every deploy renames them. For about a minute while a deploy spreads across
// the host's servers, a request for one of the new files can reach a server
// that does not have it yet. That server used to answer with the home page
// and a four-hour cache lifetime, so the browser kept "the home page" as that
// section's code for four hours and the section showed "Could not load".
//
// public/404.html makes the host answer a missing file with a real 404. This
// module handles the browser's side: when a file fails to load, refetch the
// page's script files past the cache (which replaces a bad cached copy) and
// reload once. If the reload fails too, the section's own message stands; the
// timestamp below stops this from reloading in a loop.

const KEY = "mte:recovered-at";

/** How long after one recovery attempt before another is allowed. */
export const QUIET_MS = 60_000;

/** Whether to try again, given when the last attempt in this tab was made. */
export function shouldRecover(now: number, last: number | null): boolean {
  return last === null || !Number.isFinite(last) || now - last > QUIET_MS;
}

/** The script files this page has asked for, plus the one named in the error. */
export function scriptsToRefetch(resources: readonly string[], errorMessage: string): string[] {
  const isScript = (url: string) => /\/assets\/[^?#]+\.js(?:[?#]|$)/.test(url);
  const named = /https?:\/\/\S+?\.js/.exec(errorMessage)?.[0];
  return [...new Set([...resources, ...(named ? [named] : [])].filter(isScript))];
}

export function installMissingFileRecovery(): void {
  // Vite raises this when a lazily loaded file, or one it depends on, fails.
  window.addEventListener("vite:preloadError", (event) => {
    let last: number | null = null;
    try {
      const raw = sessionStorage.getItem(KEY);
      last = raw === null ? null : Number(raw);
      if (!shouldRecover(Date.now(), last)) return;
      sessionStorage.setItem(KEY, String(Date.now()));
    } catch {
      // No session storage means no way to stop a reload loop, so do nothing
      // and let the section's "Could not load" message stand.
      return;
    }
    const message = String((event as Event & { payload?: { message?: string } }).payload?.message ?? "");
    const resources = performance.getEntriesByType("resource").map((entry) => entry.name);
    void Promise.allSettled(
      scriptsToRefetch(resources, message).map((url) => fetch(url, { cache: "reload" })),
    ).finally(() => window.location.reload());
  });
}
