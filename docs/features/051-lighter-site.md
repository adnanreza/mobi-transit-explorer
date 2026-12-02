# Spec 051 — A lighter page: SVG charts, calm motion, less to load

## Context

The owner reported that the animations felt heavy and that charts often did not load: a blank box where a chart should be. He added one of his own open tabs to the browser session, and in it both overview charts were mounted with canvases that held no drawn pixels.

That state could not be reproduced on demand. Loading the live site fresh, loading it at `/#flows`, scrolling the whole page down and back, and repeating passes all drew every chart. What could be shown on the live site was that nothing ever repaints a chart that has lost its pixels. One canvas was wiped by hand and stayed blank through idle time, scrolling inside its mount window, visibility, focus and resize events, and pointer movement. It came back only after scrolling more than 600 px away and returning, which mounts a new canvas. So the trigger is unconfirmed. The leading candidate is the browser dropping canvas contents, which spec 037 diagnosed on an iPhone and never confirmed fixed. The missing recovery is confirmed.

Measured on the live site before this change:

- 215 skeleton pulse animations running from page load, looping forever, nearly all off screen; 198 still running at the bottom of the page.
- Charts destroyed once 600 px off screen and rebuilt on return, replaying a 900 ms draw each time.
- Every section inside two stacked 700 ms fade-and-slide wrappers, under a blurred sticky header.
- One JavaScript file of 270 KB gzipped (913 KB raw) carrying all the data and Chart.js. The map file, about another 275 KB gzipped, downloaded at page load and started WebGL and tile fetches, though the map sits about 10,000 px down.
- Three font files, 175 KB, of which 90 KB was the extended-Latin file.

The owner chose, from options: rebuild the charts as SVG; keep one short fade per section and drop the rest of the motion; defer the map, split out the data, trim the fonts and stop animating the hero.

## Changes

**1. Charts are SVG and HTML, not canvas.** Chart.js and react-chartjs-2 are gone. `src/components/charts/` holds a small kit:

- `LineChart` (lines and filled areas, gaps for missing values), `BarChart` (vertical bars), `RankBars` (the horizontal ranking, built from HTML boxes so its bars keep round ends), and `MiniTrendChart` (the sparkline in the station panel).
- `ChartFrame` supplies the shared furniture: axes, legend, tooltip and hover tracking. `scale.ts` picks round axis steps and thins x labels; `paths.ts` smooths lines with monotone cubic interpolation, which never curves past a data point, so a smoothed line cannot show a peak the data lacks.
- Every shape is placed in percent of the plot box. The plot's SVG stretches to its container and strokes opt out of the stretch (`vector-effect: non-scaling-stroke`); axis labels are HTML positioned by percent. Nothing is measured, so there is no resize observer and no moment when a chart has a size of zero.
- Colours are CSS variables (`--chart-*` in src/index.css), one set per theme. A theme flip recolours the charts with no redraw; before, each chart was torn down and rebuilt.
- An empty series renders a sentence ("No data to chart here yet.") where it used to draw a bare axis or nothing.

Because a chart is now markup, it is on the page the moment its section is, it cannot lose its pixels, and it needs no mount gate. `ChartReveal`, `useViewportWindow`, the chart skeleton and the 2× pixel-ratio cap for charts are deleted. The test-mode placeholders are deleted too: unit tests now render the real charts and assert on their marks.

What looks or works differently: bars have square tops (a stretched SVG cannot round a corner evenly); the tooltip lists every series at the hovered position where Chart.js showed the single nearest point, and it slides inside the plot instead of sitting beside the pointer; there is no draw animation; the busiest-stations axis is scaled to the leader and labelled in thousands; monthly axes are labelled by year at each January. One thing is gone: clicking a legend entry used to hide that series (a Chart.js default on the hourly, membership and flows charts). The new legend is a plain key.

**2. Motion.** One rule remains: a section fades in over 300 ms, opacity only, as its first pixel arrives (`Reveal`, `.reveal` in index.css).

- Content is visible by default. `useScrollReveal` marks a section pending only when it can prove, before the first paint, that the section starts below the screen and that an observer exists to bring it back. With no IntersectionObserver, with reduced motion, or for anything already on screen, nothing is ever hidden.
- Removed: the nested per-chapter and staggered reveals, the slide, the per-section delays, the count-up on the overview numbers (which could show the final value, drop to zero and count back up), the hero's fade-up, and the `fade-up` keyframe.
- Skeletons no longer pulse. The chart and table skeletons are gone with their gates (the opportunities table is plain markup and now simply renders). The map outline and the new section outlines are still. The one exception is the boot outline in index.html, which pulses for the moment between the first byte and React mounting and is removed when the page renders.
- The sticky header and the map legend lose `backdrop-filter`; the header is a solid background.

**3. The map waits for the reader.** `Explorer` mounts `InteractiveMap` only once the map's slot is within one viewport of the screen (`useNearViewport`). Until then a still outline holds its 560 px. The download, the WebGL context and the tile requests no longer happen at page load. Someone who never scrolls to the map never downloads it.

**4. The large data loads after first paint.** `src/data/index.ts` keeps the small artifacts. `src/data/stations.ts` holds the per-station artifact (about 230 KB of JSON), the flows artifact (about 110 KB) and everything derived from them. Flows, the map section, the opportunities table, personal requests, the busiest-stations chart and the story's purpose chapter import it, and `App` loads each of those lazily behind `Deferred`: a still outline while it loads, and a sentence if its file never arrives. Before, a failed lazy import outside the map would have unmounted the whole page; there was no boundary. The files start downloading as soon as the page renders, so they are late by one round trip, not by a scroll.

**5. Fonts.** `src/fonts.css` replaces the font packages' stylesheets, which declared seven scripts each.

- Basic Latin for both typefaces comes from the packages' own files.
- Two station names (šxʷƛ̓ənəq Xwtl'e7énḵ Square and qəlɬaləməcən leləm) use six letters outside basic Latin, and those six letters were why every visitor downloaded the 90 KB extended-Latin file. `src/assets/fonts/inter-tight-names-wght-normal.woff2` is a 2.7 KB cut of that file holding only š ƛ ə ɬ ʷ ḵ, with the weight axis kept, so the names still set in Inter Tight. Inter Tight is under the SIL Open Font License with no reserved name; the licence text and the command that made the file sit beside it. The file is small enough that the build inlines it into the stylesheet.
- The comma-above mark in those names and the symbols ≈ ≤ ≥ were never in either typeface and fall to the system font, as before. JetBrains Mono's extended-Latin file held two of the six letters; it is dropped, so a station name set in the mono face draws those letters in the system font.
- The build names the Inter Tight file in a `<link rel="preload">`, so it is fetched alongside the stylesheet, not after it (`preloadHeadlineFont` in vite.config.ts).
- `src/fonts.test.ts` reads every source and data file and fails if one uses a letter neither file covers.

**6. `npm run typecheck` now checks.** It ran `tsc --noEmit` against a root config whose `files` list is empty and which only references the real projects, so it compiled nothing and always passed. It now runs `tsc -b`, the same command the build uses. Earlier specs that quote "`tsc --noEmit` clean" were covered by the build's own `tsc -b`, not by that line. `tsc -b` also now covers `e2e/` and `playwright.config.ts`, which no project had included.

## Measured

Sizes are gzipped, from the production build on each side.

| | Before | After |
| --- | ---: | ---: |
| JavaScript the first screen waits on | 270 KB | 126 KB |
| JavaScript at page load, all told | 543 KB (with the map) | 214 KB (map not loaded) |
| Fonts at page load | 175 KB, 3 files | 85 KB, 2 files |
| Running animations at load | 219 (215 looping) | 0 |
| Canvases at load | 3 | 0 |
| Map requests at load | chunk, style, tiles | none |

Main-thread work was measured in Chromium with the CPU slowed 4×, twice per side, the live site against the local production build:

- First 3.5 seconds: long tasks fell from 9–10 (1,131–1,342 ms, of which 681–842 ms blocking) to 3–4 (512–714 ms, 362–514 ms blocking).
- A scripted scroll to the bottom and back: the old build recorded 0–1 long tasks (0–65 ms), the new one 5–9 (585–1,193 ms). Tracing those frames put all of them at the map: its file being evaluated and WebGL starting as the reader comes within a viewport of it. That work used to happen during page load. It has moved, not shrunk. Someone who scrolls all the way to the map does about the same total work as before; someone who does not, never does it.
- Chart work during the scroll does not show up as long tasks on either side, so this measurement does not show the SVG charts making scrolling faster. What it shows is that the page load is about half the work it was and that nothing loops.

## Fixes from the pre-merge diff review

The first commit passed every test (Vitest 137, Playwright 11) and the review still found these. The reviewer drove Chromium and WebKit against the local build and the live site.

- *Tooltips ran off phone screens.* Sat beside the pointer, the flows tooltip ended 42 px past a 390 px viewport (76 px at 320) and made the whole page scroll sideways until the next tap. The write-up had claimed no horizontal overflow at 390 px; that was checked at load, not with a tooltip open. The tooltip now slides from the plot's left edge to its right as the pointer crosses, so it is inside the plot at every position.
- *Pinch-zoom was blocked over every chart.* `touch-action: pan-y` allows vertical scrolling and nothing else. It is now `pan-y pinch-zoom`.
- *Axis labels collided.* "2017-01" ran into "2019-01" on phones and into "2018-01" at 640 px; the e-bike chart's last label hung off the chart; the ranking's "20,000" touched "30,000" at 320 px. Line-chart labels now slide from left-aligned at the first point to right-aligned at the last, which keeps every gap equal. Monthly axes are labelled by year at each January, which also stops the stride drifting off January once the record is not a whole number of years. The ranking's axis is labelled in thousands.
- *The tests passed with visibly broken charts.* One scratch build with bars hung from the top, line geometry shifted by a point, the seasons emphasis inverted, the blue colour variable deleted and the plot squeezed to a third of its box passed all 11 browser tests, and most of those passed Vitest alone. Tests now pin where each line starts and ends against its values, that bars stand on the baseline, each series' colour, and which marks carry the accent in every story chart; the browser test checks that every mark paints and that the plot fills most of its box. New browser tests cover label spacing at 320, 390, 640 and 1280 px, tapped tooltips at 320 and 390 px, and printing.
- *A tapped ranking tooltip could not be dismissed.* It now goes away on a tap elsewhere, like the others. A touch that turns into a scroll no longer leaves a tooltip behind, and a pen clears on leave like a mouse.
- *Section outlines were far from the real heights on phones* (the signals table by 1,213 px at 390 px), and two comments said the page "does not jump". The outlines now use the sections' measured heights at 390 px and 1280 px, and the comments say what is true: widths in between are approximate, and browsers' scroll anchoring absorbs the difference. A deep link with the data delayed 4 seconds held its target in both engines.
- *Printing left unscrolled sections blank.* The live site does the same, so this was not new. A print rule now shows every section.
- *Smaller things.* The reveal read only the first observer entry, which could miss an arrival delivered as "off, then on" (seen 14 times in 210 in a synthetic flood, never in 224 real loads). `yTicks` threw on Infinity and on a denormal; it now returns a unit axis. A one-point series drew axes and no mark; it now draws a dot. Each chart sits in its own error boundary, so a chart that throws shows a sentence and the page stays up. A chapter that fails to load keeps its anchor. Sizes in this document were in mixed units; fonts are 175 KB before and 85 KB after in the unit the JavaScript rows use.

Left as found: one deep-link run in the review did not scroll to its section (`#opportunities`, data delayed 4 seconds) and 55 repeats all did. `scroll-to-hash.ts` is unchanged by this work.

## Verification

- Unit: Vitest 151 tests in 26 files. New: scale and path arithmetic (round steps, no overshoot past the data, gaps), the chart components (marks per series, hover and touch tooltips, empty state), `Reveal` (visible by default; pending only below the screen with an observer; never under reduced motion or without an observer), `Deferred` (a failed part leaves the rest of the page up), font coverage. The story test now asserts every chapter draws real marks and that no canvas exists.
- Browser, against the production build (`e2e/lightweight.spec.ts`, 12 new, 18 in all): all eleven charts drawn at load with marks that have size on screen and paint; no animation still running once the page settles; no map request until the reader nears the map, then a visible map canvas; no section left below full opacity anywhere on the way down the page (computed opacity, polled); the served HTML names neither the station data nor the map, preloads the Inter Tight file, and no extended-Latin font is requested.
- Existing browser tests still pass: arriving at `/#map`, `/#flows` and `/#methodology` lands on the section; the theme-flip race; the legend.
- By eye, at 1280 px and 390 px, both themes: overview, all eight story charts, the flows chart with its tooltip. No horizontal overflow at 390 px. No console errors on a full scroll.
- `tsc -b` clean; production build green; `make check-artifacts` unaffected (no pipeline or data change).

Not verified:

- A real iPhone, where spec 037 placed the blank charts. An SVG has no backing store for Safari to purge, so the failure class is gone by construction, but nobody has looked at the new charts on the device. *Checked afterwards, on 2026-12-01:* the owner looked at the live site in Safari on an iPhone, after specs 051 to 057 had shipped, and the charts look good. That is a look at the page, not a test of each path: the recovery in spec 055 was not exercised on the device.
- The owner's own look at the new charts. Every chart is redrawn and the page moves differently, so this stops before deploy.
- Sizes on Cloudflare, which compresses with Brotli and will come in under the gzip figures above.

## Lifecycle

Branch `perf/051-lighter-site` → investigation on the live site → owner's choices → implementation → tests and browser checks → adversarial diff review → fixes above → gates rerun → owner's look at a local build → merge → push → deploy.
