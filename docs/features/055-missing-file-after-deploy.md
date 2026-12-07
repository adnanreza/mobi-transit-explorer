# Spec 055 — A file that goes missing in a deploy no longer breaks a section for hours

## Context

Spec 051 split the page into files that load after the first screen: six lazily loaded parts that pull eight files at page load, and the map when the reader nears it. A deploy renames every file whose contents changed. The live check after spec 054's deploy showed "Could not load the busiest-stations chart." where the chart should be, and it was still showing several minutes later in the same browser, while the same address fetched from the command line returned the file correctly.

What happened, reproduced against the live site:

- A deploy takes about a minute to reach all of Cloudflare's servers. During that minute, three requests for the home page a few seconds apart returned the old page once and the new one twice.
- A request for one of the new files that reaches a server without it gets no "not found". The site had no `404.html`, and Cloudflare Pages treats a site without one as a single-page application: it answers every unknown address with the home page and status 200. `curl` on a made-up address under `/assets/` returned `HTTP 200`, `content-type: text/html` and `cache-control: public, max-age=14400, must-revalidate`.
- So the browser asked for a script, received the home page, refused to run HTML as a script, and then kept that answer for four hours. Every visit in that time reused it. The section's boundary (spec 051) kept the rest of the page up and showed its message, as designed, but the section stayed broken until the cache entry expired or the next deploy renamed the file.

This predates spec 051 for the one lazily loaded file the site then had (the map). Spec 051 made it eight files at page load, so it became likely for anyone who opens the site within a minute of a deploy, which happens on every post-deploy check.

An earlier guess, that a file kept its name across deploys while its contents changed, was tested and is wrong: building the previous release separately gave no file with the same name and different contents. Files whose contents did not change keep their names (six did between the two most recent deploys), which is correct.

The four-hour lifetime comes from the zone's cache settings on the custom domain, not from Pages: the same fallback on `pages.dev` carries `max-age=0`. The edge was not caching it (repeat requests show `MISS` then `EXPIRED`); the browser was.

## Changes

**1. A real 404.** `public/404.html` is a small page ("There is no page at this address", a link home, light or dark by the system setting, no script). Its presence is the fix: with it Cloudflare answers an unknown address with status 404. Measured on a preview deployment of this branch: a made-up address under `/assets/` returns `HTTP 404` with `cache-control: no-store`. Chromium asks again on the next load. WebKit does not: the review found it reuses even a `404 no-store` for a file requested through a module preload, on reload and on a fresh navigation in the same tab, so the 404 alone is not enough there and change 2 is what clears it. The site is one page and uses no client-side routes, so nothing relied on the fallback.

**2. Recovery in the browser.** `src/lib/recover-missing-file.ts`, installed from `src/main.tsx`, listens for the event Vite raises when a lazily loaded file fails. It refetches the page's script and style files past the HTTP cache (`fetch(url, { cache: "reload" })`, each file once, given up on after 8 seconds), which replaces a bad copy the browser has kept, so that a reload gets the real file. That refetch always runs. The page then reloads itself only when all of these hold:

- A refetch got an answer. If none did, the connection is down, and a reload would swap a readable page for the browser's error page.
- The page is under 10 seconds old. A file that fails at page load can be retried at no cost to the reader. The map's file failing minutes in would throw the reader back to the top, so there the section's own message is left to stand and the reader's own reload works because the refetch already ran.
- It has not reloaded in the last minute (a timestamp in session storage), so a file that is really gone cannot put the page in a loop. With no session storage it does not reload.

An inline script in `index.html` does the same for the main script and the files it imports, which the module cannot cover: if the main script never arrives, the module never runs and the reader is left on the pulsing outline. It ignores scripts from other origins, so an ad blocker stopping a third-party script cannot reload the page, and it shares the timestamp so the two cannot reload in turn.

This covers what the 404 cannot: a tab opened before a deploy that asks for an old file afterwards, a browser that already holds a bad copy from before this change, and WebKit's kept 404.

**3. Nothing else.** No cache header is set for `/assets/*`. A rule there would also apply to the 404 for a missing file, and a long lifetime on that answer would recreate the problem.

## Verification

- Before, on the live site: `/assets/does-not-exist-12345.js` → `200`, `text/html`, `max-age=14400`.
- After, on a preview deployment of this branch: the same address → `404`, `no-store`; `/no-such-page` → `404`, `no-store`; `/` and a real script → `200`.
- Unit: the once-a-minute rule at its boundary and with a mangled stored value; no reload for a page older than 10 seconds; which addresses are refetched (the page's own scripts and styles and the one the error names, each once; not fonts, map tiles or third-party scripts; WebKit's error messages name no file and the resource list still covers it).
- Browser, against the production build (`e2e/lightweight.spec.ts`, 4 new, 25 in all): a section file answered once with HTML and status 200 is refetched once, the page reloads exactly once and the section appears; a section file that always fails leads to exactly one reload, then the message, still there afterwards, with the rest of the page intact; going offline and scrolling to the map shows the map's message with no reload and the page still there; the main script answered once with a 404 is refetched once and the page appears after one reload. These tests intercept requests, which bypasses the HTTP cache, so they show what the page does, not that the refetch replaces a cached copy.
- Against a real cache (the review's stand-in server, no interception, Chromium 149 and WebKit 26.5): with no recovery both engines reuse the bad copy on a new navigation, a new tab and a reload; `cache: "reload"` replaces the copy a later import reads in both, including when the body arrives three seconds after the headers; with every lazy file poisoned there is one refetch round, one reload, and everything recovers; with a file permanently missing there are two loads in 67 seconds and no loop.
- `tsc -b` clean; Vitest and pytest unchanged apart from the two new unit tests; `make check-artifacts` unaffected (no data or pipeline change).

Not verified:

- The production domain's answer for a missing file. The preview address was measured; the production domain sits behind zone cache settings that turn `max-age=0` on a script into `max-age=14400`. Cloudflare's documentation says `no-store` is not cached but does not say whether Browser Cache TTL rewrites it. To be measured after deploy with two requests each to a made-up `.js`, a made-up `.css`, a made-up page, `/robots.txt`, `/favicon.ico` and an old file name; a pass is `404`, `no-store`, no `age` or `expires`, on both. If a 404 came back with `max-age=14400`, the zone's Browser Cache TTL would need to be set to respect existing headers.
- Firefox, and Safari itself. WebKit here is Playwright's build.
- The inline script against a real cache in WebKit. The review found a reload-once script there cures the main script but not a file it imports; the version here also refetches the preloaded files, which is the cure the review measured for lazy files, but that combination was not run against a real cache.

Left as found:

- A reload still moves a reader who arrived with a section anchor back to that anchor, and in WebKit to the top. The 10-second rule keeps that to page load, when nobody has scrolled.

## Fixes from the pre-merge diff review

The review confirmed the diagnosis and the 404, and tested the first version of the recovery against a real cache in two engines. It found:

- *A dropped connection replaced the whole page with the browser's error page.* The first version reloaded unconditionally. Go offline, scroll to the map: Chromium landed on its error page with nothing left of the site, where without the handler the page stayed and the map showed its message. It now reloads only if a refetch got an answer.
- *One refetch that never answered blocked recovery for good.* Each refetch now gives up after 8 seconds.
- *WebKit keeps a `404 no-store` for a preloaded file, and the once-a-minute rule blocked the cure.* The rule skipped the refetch as well as the reload, so the reader's own reloads kept failing for a minute. The refetch now always runs and the rule applies to the reload only.
- *The test named "is refetched" passed with the refetch deleted.* It now counts the refetch. The second test re-checks its message after the wait.
- *A bad cached copy of the map's stylesheet was not healed.* Style files are refetched too.
- *This write-up overclaimed* in five places (every file renamed; seven files; a browser cannot keep a 404; both themes; what was verified). Corrected above.

Also from the review: the page no longer reloads itself once it is 10 seconds old; the timestamp is written again at the reload; the main script is covered by the inline script; the 404 page links the icon, so the browser does not ask for `/favicon.ico` and get a 404 of its own.

## Lifecycle

Branch `fix/055-missing-file-after-deploy` → cause reproduced on the live site → fix → preview deployment to measure the 404 → tests → adversarial diff review → fixes above → gates rerun → merge → push → deploy → measure the production domain's 404.
