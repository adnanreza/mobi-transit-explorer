# Spec 059 — Lighter entry bundle, split flow data, and exact-path immutable asset caching

## Context

A live Core Web Vitals and bundle audit against `https://mobi-transit-explorer.adnanreza.com` (desktop unthrottled + mobile 390×844 at 4× CPU and Fast 4G 1.6 Mbps / 150 ms RTT) showed strong desktop metrics (77 ms TTFB, 376 ms FCP/LCP, 0.000 CLS, 30 ms TBT, 64 ms INP), but three concrete opportunities on throttled mobile and repeat visits:

1. **Main entry bundle weight and startup TBT.** On mobile 4G, TBT reached 385 ms (four long tasks: 80, 254, 60, and 191 ms) and FCP/LCP sat at 1,792 ms (just under the 1,800 ms FCP threshold). Sourcemap analysis of `dist/assets/index-*.js` (327.1 KB minified / 107.8 KB gzip; 131.1 KB gzip across entry chunks `index` + `jsx-runtime` + `utils`) showed that `WeatherModelBlock.tsx` (thousands of pixels below the fold) was eagerly imported in `src/App.tsx` and was the sole eager consumer of `@/components/ui/select`, pulling `@radix-ui/react-select`, `@floating-ui/*`, `react-remove-scroll`, `tslib`, and `aria-hidden` (~210 KB of source) into the critical path, alongside `Methodology.tsx` (21 KB source) at the bottom of the page.
2. **Coupled `stations.json` + `flows.json` chunk.** `src/data/stations.ts` imported both `stations.json` (237.4 KB) and `flows.json` (110.9 KB) into a single 320.0 KB (76.7 KB gzip) chunk, even though only `FlowsSection` reads `flows.json`.
3. **4-hour cache lifetime on content-hashed assets.** Every file under `/assets/*` (~315 KB across 15 requests) returned `cache-control: public, max-age=14400, must-revalidate` and `cf-cache-status: REVALIDATED` on Cloudflare Pages. Spec 055 deliberately avoided a wildcard `/assets/*` rule in `_headers` because Cloudflare Pages applies `_headers` rules even to 404 responses, which would cache a missing mid-deploy chunk for a year.

## Changes

1. **Exact-path immutable asset headers (`src/lib/asset-headers.ts`, `vite.config.ts`).**
   - Added a post-phase build-only Vite plugin (`immutableAssetHeaders`, `enforce: "post"`) that writes `dist/_headers` with one exact-path rule (`Cache-Control: public, max-age=31536000, immutable`) per emitted non-sourcemap file under `assets/` (currently 19 rules, well within Cloudflare Pages' 100-rule limit).
   - Deliberately rejects wildcards (`*`), Cloudflare named placeholders (`:name`), fragments/queries (`#`, `?`), non-`assets/` files (`/`, `/404.html`, `og-image.png`, `favicon.svg`), and `.map` files, so a request for a missing or unpropagated filename under `/assets/` matches no rule and retains Cloudflare's `404` + `no-store` behaviour from spec 055.
   - Throws at build time if zero assets are emitted or if the count exceeds Cloudflare Pages' 100-rule `_headers` ceiling.

2. **Lazy-loaded Forecast and Methodology sections (`src/App.tsx`).**
   - Converted `WeatherModelBlock` and `Methodology` to `React.lazy` wrapped in `<Deferred>` with `<SectionGhost>` outlines sized to each section's measured heights at 390 px and 1280 px (`min-h-[66rem] xl:min-h-[34rem]` for Forecast; `min-h-[682rem] xl:min-h-[340rem]` for Methodology).
   - Outer `<PageSection id="forecast">` and `<PageSection id="methodology">` and their headings remain synchronous so nav scrollspy, `/#methodology` hash landing, and initial semantic structure stay unchanged.
   - Moves `@radix-ui/react-select` + Floating UI into a separate `select-*.js` chunk (75.3 KB raw / 26.0 KB gzip), `WeatherModelBlock-*.js` (5.2 KB / 2.2 KB gzip), and `Methodology-*.js` (18.6 KB / 7.6 KB gzip).

3. **Split `flows.json` into its own module (`src/data/flows.ts`).**
   - Extracted `flows` from `src/data/stations.ts` into `src/data/flows.ts` and updated imports in `FlowsSection`, `flowsContent`, and their tests plus `src/data/generated.test.ts`.
   - `stations-*.js` drops from 320.0 KB (76.7 KB gzip) to 214.5 KB (39.8 KB gzip), while `flows.json` ships in `FlowsSection-*.js` (111.1 KB / 38.9 KB gzip).

4. **Tests and docs.**
   - Added `src/lib/asset-headers.test.ts` (exact-path alternating rules, wildcard and `:placeholder` rejection, empty-bundle error, exact 100 vs 101 ceiling).
   - Extended `e2e/lightweight.spec.ts` to assert `dist/index.html` does not preload `WeatherModelBlock-`, `Methodology-`, `FlowsSection-`, or `select-`, to validate every exact-path rule and indented `Cache-Control` line in `dist/_headers` against recursive `dist/assets/` files, and to verify `flows.json` stays absent from `stations-*.js`.
   - Updated `README.md` (entry-bundle size, split data-chunk sizes, and `dist/_headers` deployment note) and `docs/roadmap-v2.md`.

## Measured before / after (local production build, 390×844, 4× CPU, Fast 4G 1.6 Mbps / 150 ms RTT)

| Measure | Before | After | Delta |
| --- | ---: | ---: | ---: |
| Entry JS (`index` + `jsx-runtime` + `utils`, gzip) | 131.1 KB | 96.7 KB | −34.4 KB (−26.2%) |
| `index-*.js` alone (raw / gzip) | 327.1 / 107.8 KB | 228.7 / 73.4 KB | −98.5 KB raw / −34.4 KB gzip (−31.9% gzip) |
| `stations-*.js` (raw / gzip) | 320.0 / 76.7 KB | 214.5 / 39.8 KB | −105.4 KB raw / −36.9 KB gzip (−48.1% gzip) |
| Mobile LCP (local Fast 4G, 4× CPU) | 1,600 ms | 1,292 ms | −308 ms (−19.3%) |
| Mobile TBT (local Fast 4G, 4× CPU) | 415 ms | 241 ms | −174 ms (−41.9%) |
| Startup longest task | 234 ms | 118 ms | −116 ms (−49.6%) |
| Mobile CLS | 0.000 | 0.000 | 0 |

## Fixes from the pre-merge diff review

An independent adversarial review of `main..HEAD` returned `SHIP WITH FIXES` and caught three blocking issues plus minor polish items, all fixed before merging:

- **Toothless `dist/_headers` E2E test (`e2e/lightweight.spec.ts`):** the first version stripped indentation with `.trim()` and only checked `/assets/...` paths, so a missing or broken `Cache-Control` line or wrong indentation still passed. Now parses raw lines without trimming, asserts every unindented exact path `/assets/...` is immediately followed by `  Cache-Control: public, max-age=31536000, immutable`, walks `dist/assets/` recursively for files, and asserts `stations-*.js` does not contain `networkDailyRebalancing`.
- **Cloudflare `:placeholder` syntax & empty-bundle guard (`src/lib/asset-headers.ts`, `src/lib/asset-headers.test.ts`):** tightened the path filter to reject `:`, `#`, and `?` (Cloudflare Pages treats `:name` as a wildcard placeholder), added an empty-bundle error guard, and strengthened the unit tests to pass wildcard/placeholder inputs, assert every alternating rule line, and test the exact 100 vs 101 ceiling.
- **`README.md` deployment note contradiction:** updated "No server-side configuration." to "No server-side runtime; the build emits `dist/_headers` with exact-path cache rules for Cloudflare Pages."
- **Minor polish:** added `enforce: "post"` to `immutableAssetHeaders()` in `vite.config.ts`, updated `src/components/Deferred.tsx`'s header comment, and tightened percentages and decimal kB labels in this spec.

## Verification

- Gates rerun after review fixes: `npm run typecheck` clean; Vitest 186 passed across 30 files; `npm run build` green (`dist/_headers` 19 exact-path rules); Playwright E2E 26 passed; pytest 244 passed; `make check-artifacts` PASS (17 of 17 ok).
- Deployed to Cloudflare Pages (`705a8cb4.mobi-transit-explorer.pages.dev` → `https://mobi-transit-explorer.adnanreza.com`) and verified live:
  - Existing hashed assets (`/assets/index-BvhLOS54.js`, `/assets/index-B5FrlCj1.css`, `/assets/inter-tight-latin-wght-normal-DX-nOvPD.woff2`, `/assets/stations-CmknXbCc.js`, `/assets/FlowsSection-C6qII819.js`): `HTTP/2 200`, `cache-control: public, max-age=31536000, immutable` (not clamped by the custom domain's 4-hour zone TTL).
  - Missing paths tested twice each (`/assets/does-not-exist-12345.js`, `/assets/does-not-exist-12345.css`, `/no-such-page`, `/robots.txt`, `/favicon.ico`): `HTTP/2 404`, `cache-control: no-store`, no `age` or `expires` header (spec 055 preserved).
  - `/` returns `200`, `cache-control: public, max-age=0, must-revalidate`, with `og:image*` and `twitter:*` tags; `/og-image.png` returns `200`, `image/png`.
  - Live browser smoke check: 11 charts drawn, Forecast and Methodology rendered, MapLibre canvas loaded with theme double-flip intact, `/#methodology` landed at `y = 96 px`, zero console/page errors.
  - Live CWV before → after (mobile 390×844, 4× CPU, Fast 4G): FCP/LCP `1,792 ms → 1,612 ms`, TBT `385 ms → 252 ms`, CLS `0.000 → 0.000`; desktop TBT `30 ms → 10 ms`.

## Lifecycle

Branch `perf/059-entry-bundle-and-caching` from `main` at `28986fc` → live CWV + sourcemap audit → spec 055 `_headers` check → exact-path `dist/_headers` plugin + lazy Forecast/Methodology + split `src/data/flows.ts` → local before/after measurement → gates green → commit `790e91b` → pre-merge adversarial diff review (`SHIP WITH FIXES`) → fixes above → gates rerun → commit → merge to `main` → push → Cloudflare Pages deploy → live post-deploy checks.
