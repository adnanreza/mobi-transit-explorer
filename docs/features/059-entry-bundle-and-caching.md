# Spec 059 — Lighter entry bundle, split flow data, and exact-path immutable asset caching

## Context

A live Core Web Vitals and bundle audit against `https://mobi-transit-explorer.adnanreza.com` (desktop unthrottled + mobile 390×844 at 4× CPU and Fast 4G 1.6 Mbps / 150 ms RTT) showed strong desktop metrics (77 ms TTFB, 376 ms FCP/LCP, 0.000 CLS, 30 ms TBT, 64 ms INP), but three concrete opportunities on throttled mobile and repeat visits:

1. **Main entry bundle weight and startup TBT.** On mobile 4G, TBT reached 385 ms (four long tasks: 80, 254, 60, and 191 ms) and FCP/LCP sat at 1,792 ms (just under the 1,800 ms FCP threshold). Sourcemap analysis of `dist/assets/index-*.js` (327.1 KB minified / 107.8 KB gzip; 131.1 KB gzip across entry chunks `index` + `jsx-runtime` + `utils`) showed that `WeatherModelBlock.tsx` (thousands of pixels below the fold) was eagerly imported in `src/App.tsx` and was the sole eager consumer of `@/components/ui/select`, pulling `@radix-ui/react-select`, `@floating-ui/*`, `react-remove-scroll`, `tslib`, and `aria-hidden` (~210 KB of source) into the critical path, alongside `Methodology.tsx` (21 KB source) at the bottom of the page.
2. **Coupled `stations.json` + `flows.json` chunk.** `src/data/stations.ts` imported both `stations.json` (232 KB) and `flows.json` (108 KB) into a single 320.0 KB (76.7 KB gzip) chunk, even though only `FlowsSection` reads `flows.json`.
3. **4-hour cache lifetime on content-hashed assets.** Every file under `/assets/*` (~315 KB across 15 requests) returned `cache-control: public, max-age=14400, must-revalidate` and `cf-cache-status: REVALIDATED` on Cloudflare Pages. Spec 055 deliberately avoided a wildcard `/assets/*` rule in `_headers` because Cloudflare Pages applies `_headers` rules even to 404 responses, which would cache a missing mid-deploy chunk for a year.

## Changes

1. **Exact-path immutable asset headers (`src/lib/asset-headers.ts`, `vite.config.ts`).**
   - Added a build-only Vite plugin (`immutableAssetHeaders`) that writes `dist/_headers` with one exact-path rule (`Cache-Control: public, max-age=31536000, immutable`) per emitted non-sourcemap file under `assets/` (currently 19 rules, well within Cloudflare Pages' 100-rule limit).
   - Deliberately never emits a wildcard (`/assets/*`), so a request for a missing or unpropagated filename under `/assets/` matches no rule and retains Cloudflare's `404` + `no-store` behaviour from spec 055. HTML (`/`, `/404.html`) and unhashed public files (`og-image.png`, `favicon.svg`) are excluded.
   - Throws at build time if the emitted asset count ever exceeds Cloudflare Pages' 100-rule `_headers` ceiling.

2. **Lazy-loaded Forecast and Methodology sections (`src/App.tsx`).**
   - Converted `WeatherModelBlock` and `Methodology` to `React.lazy` wrapped in `<Deferred>` with `<SectionGhost>` outlines sized to each section's measured heights at 390 px and 1280 px (`min-h-[66rem] xl:min-h-[34rem]` for Forecast; `min-h-[682rem] xl:min-h-[340rem]` for Methodology).
   - Outer `<PageSection id="forecast">` and `<PageSection id="methodology">` and their headings remain synchronous so nav scrollspy, `/#methodology` hash landing, and initial semantic structure stay unchanged.
   - Moves `@radix-ui/react-select` + Floating UI into a separate `select-*.js` chunk (75.3 KB raw / 26.0 KB gzip), `WeatherModelBlock-*.js` (5.2 KB / 2.2 KB gzip), and `Methodology-*.js` (18.6 KB / 7.6 KB gzip).

3. **Split `flows.json` into its own module (`src/data/flows.ts`).**
   - Extracted `flows` from `src/data/stations.ts` into `src/data/flows.ts` and updated imports in `FlowsSection`, `flowsContent`, and their tests plus `src/data/generated.test.ts`.
   - `stations-*.js` drops from 320.0 KB (76.7 KB gzip) to 214.5 KB (39.8 KB gzip), while `flows.json` ships in `FlowsSection-*.js` (111.1 KB / 38.9 KB gzip).

4. **Tests and docs.**
   - Added `src/lib/asset-headers.test.ts` (exact-path rules, zero wildcards, excludes non-asset files and `.map` files, 100-rule ceiling guard).
   - Extended `e2e/lightweight.spec.ts` to assert `dist/index.html` does not preload `WeatherModelBlock-`, `Methodology-`, `FlowsSection-`, or `select-`, and to verify `dist/_headers` matches emitted `dist/assets/*` 1-to-1 with zero wildcards.
   - Updated `README.md` entry-bundle and data-chunk size notes and `docs/roadmap-v2.md`.

## Measured before / after (local production build, 390×844, 4× CPU, Fast 4G 1.6 Mbps / 150 ms RTT)

| Measure | Before | After | Delta |
| --- | ---: | ---: | ---: |
| Entry JS (`index` + `jsx-runtime` + `utils`, gzip) | 131.1 KB | 96.7 KB | −34.4 KB (−26.3%) |
| `index-*.js` alone (raw / gzip) | 327.1 / 107.8 KB | 228.7 / 73.4 KB | −98.5 / −34.4 KB (−31.9%) |
| `stations-*.js` (raw / gzip) | 320.0 / 76.7 KB | 214.5 / 39.8 KB | −105.4 / −36.9 KB (−48.1%) |
| Mobile LCP (local Fast 4G, 4× CPU) | 1,600 ms | 1,292 ms | −308 ms (−19.3%) |
| Mobile TBT (local Fast 4G, 4× CPU) | 415 ms | 241 ms | −174 ms (−41.9%) |
| Startup longest task | 234 ms | 118 ms | −116 ms (−49.6%) |
| Mobile CLS | 0.000 | 0.000 | 0 |

## Verification

- Gates to run before review and rerun after any review fixes: `npm run typecheck`, `npm run test`, `npm run build`, `npm run test:e2e`, `.venv/bin/python -m pytest pipeline/tests`, and `make check-artifacts`.
- Note: live Cloudflare Pages `Cache-Control` response headers on an existing asset vs a missing `/assets/does-not-exist.js` (404) should be confirmed once `dist/` is deployed.
