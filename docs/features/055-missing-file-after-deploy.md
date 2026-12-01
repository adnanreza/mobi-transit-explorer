# Spec 055 — A file that goes missing in a deploy no longer breaks a section for hours

## Context

Spec 051 split the page into files that load after the first screen: seven of them at page load and the map when the reader nears it. Every deploy renames all of them. The live check after spec 054's deploy showed "Could not load the busiest-stations chart." where the chart should be, and it was still showing several minutes later in the same browser, while the same address fetched from the command line returned the file correctly.

What happened, reproduced against the live site:

- A deploy takes about a minute to reach all of Cloudflare's servers. During that minute, three requests for the home page a few seconds apart returned the old page once and the new one twice.
- A request for one of the new files that reaches a server without it gets no "not found". The site had no `404.html`, and Cloudflare Pages treats a site without one as a single-page application: it answers every unknown address with the home page and status 200. `curl` on a made-up address under `/assets/` returned `HTTP 200`, `content-type: text/html` and `cache-control: public, max-age=14400, must-revalidate`.
- So the browser asked for a script, received the home page, refused to run HTML as a script, and then kept that answer for four hours. Every visit in that time reused it. The section's boundary (spec 051) kept the rest of the page up and showed its message, as designed, but the section stayed broken until the cache entry expired or the next deploy renamed the file.

This predates spec 051 for the one lazily loaded file the site then had (the map). Spec 051 made it seven files at page load, so it became likely for anyone who opens the site within a minute of a deploy. The owner does exactly that.

An earlier guess, that a file kept its name across deploys while its contents changed, was tested and is wrong: building the previous release separately gave a different name for every file.

## Changes

**1. A real 404.** `public/404.html` is a small page ("There is no page at this address", a link home, both themes, no script). Its presence is the fix: with it Cloudflare answers an unknown address with status 404. Measured on a preview deployment of this branch: a made-up address under `/assets/` returns `HTTP 404` with `cache-control: no-store`, so a browser cannot keep it. The site is one page and uses no client-side routes, so nothing relied on the fallback.

**2. Recovery in the browser.** `src/lib/recover-missing-file.ts`, installed from `src/main.tsx`, listens for the event Vite raises when a lazily loaded file fails. It refetches the page's script files past the HTTP cache (`fetch(url, { cache: "reload" })`), which replaces a bad cached copy, and then reloads the page once. A timestamp in session storage allows one attempt a minute, so a file that is really gone cannot put the page in a reload loop; after the one reload the section's own "Could not load" message stands. With no session storage it does nothing. This covers what the 404 cannot: a tab opened before a deploy that asks for an old file afterwards, and a browser that already holds a bad copy from before this change.

**3. Nothing else.** No cache header is set for `/assets/*`. A rule there would also apply to the 404 for a missing file, and a long lifetime on that answer would recreate the problem.

## Verification

- Before, on the live site: `/assets/does-not-exist-12345.js` → `200`, `text/html`, `max-age=14400`.
- After, on a preview deployment of this branch: the same address → `404`, `no-store`; `/no-such-page` → `404`, `no-store`; `/` and a real script → `200`.
- Unit: the once-a-minute rule at its boundary and with a mangled stored value; which addresses are refetched (the page's own scripts and the one the error names, each once; not styles, fonts, map tiles or third-party scripts).
- Browser, against the production build (`e2e/lightweight.spec.ts`, 2 new, 23 in all): a section file answered once with HTML and status 200 leads to exactly one reload and the section appears; a section file that always fails leads to exactly one reload, then the message, with the rest of the page intact.
- `tsc -b` clean; Vitest and pytest unchanged apart from the two new unit tests; `make check-artifacts` unaffected (no data or pipeline change).

Not verified:

- The custom domain's answer for a missing file. The preview address was measured; the production domain sits behind the same zone's cache settings (its scripts carry `max-age=14400` where the preview's carry `max-age=0`), so the 404's `no-store` is checked there after deploy.
- The recovery against a real poisoned cache entry. The browser tests intercept requests, which bypasses the HTTP cache, so they prove the reload-once logic, not that `cache: "reload"` replaces a cached copy in every browser.
- Safari and Firefox.

## Lifecycle

Branch `fix/055-missing-file-after-deploy` → cause reproduced on the live site → fix → preview deployment to measure the 404 → tests → adversarial diff review → merge → push → deploy → check the production domain's 404.
