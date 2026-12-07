import fs from "node:fs";
import path from "node:path";
import { expect, test } from "playwright/test";

// Spec 051. The page used to draw its charts on canvases that were mounted
// and torn down as they scrolled, ran 215 looping skeleton animations, and
// downloaded and started the WebGL map at page load, 10,000px above where
// anyone could see it. A canvas could also lose its pixels with nothing to
// repaint it, which the owner saw as blank boxes where charts should be.
// These run against the production bundle because jsdom has no layout, no
// compositor and no network.

test("every chart is drawn at load, as markup, without scrolling to it", async ({ page }) => {
  await page.goto("/");
  // Eleven charts; two of them arrive with the station data just after paint.
  const charts = page.locator("main [role='img']:has(svg), main [role='img']:has([data-bar])");
  await expect(charts).toHaveCount(11);
  const drawn = await charts.evaluateAll((els) =>
    els.map((el) => {
      const marks = [...el.querySelectorAll("svg path, svg rect, [data-bar]")];
      const sized = marks.filter((mark) => {
        const box = mark.getBoundingClientRect();
        return box.width > 1 && box.height > 1;
      });
      return { label: (el.getAttribute("aria-label") ?? "").slice(0, 40), marks: marks.length, sized: sized.length };
    }),
  );
  for (const chart of drawn) {
    expect(chart.marks, chart.label).toBeGreaterThan(0);
    // Marks with real size on screen: the chart is laid out, not collapsed.
    expect(chart.sized, chart.label).toBeGreaterThan(0);
  }
  // A mark can be in the document, have size, and still be invisible: a
  // colour variable that failed to resolve paints nothing, and a plot row
  // that collapsed leaves a sliver. So: every mark has ink, and the plot
  // fills most of its box.
  const visible = await charts.evaluateAll((els) =>
    els.map((el) => {
      const label = (el.getAttribute("aria-label") ?? "").slice(0, 40);
      const inkless = [...el.querySelectorAll<SVGElement | HTMLElement>("svg path, svg rect, [data-bar]")].filter((mark) => {
        const style = getComputedStyle(mark);
        const paints = (value: string) => value !== "none" && value !== "transparent" && value !== "rgba(0, 0, 0, 0)" && value !== "";
        return mark.matches("[data-bar]") ? !paints(style.backgroundColor) : !paints(style.stroke) && !paints(style.fill);
      }).length;
      const plot = el.querySelector("svg, [data-bar]")?.closest("svg, ul")?.getBoundingClientRect();
      return { label, inkless, plotShare: plot ? plot.height / el.getBoundingClientRect().height : 0 };
    }),
  );
  for (const chart of visible) {
    expect(chart.inkless, chart.label).toBe(0);
    expect(chart.plotShare, chart.label).toBeGreaterThan(0.6);
  }
  // Nothing on the page is a canvas until the map starts.
  expect(await page.locator("canvas").count()).toBe(0);
});

test("nothing loops: no animation is still running once the page has settled", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator("main [role='img']:has(svg)").first()).toBeVisible();
  await page.waitForTimeout(1200);
  const running = await page.evaluate(() =>
    document
      .getAnimations()
      .filter((a) => a.playState === "running")
      .map((a) => (a as CSSAnimation).animationName ?? "transition"),
  );
  expect(running).toEqual([]);
});

test("the map is neither downloaded nor started until the reader nears it", async ({ page }) => {
  const mapRequests: string[] = [];
  page.on("request", (request) => {
    if (/InteractiveMap|openfreemap/.test(request.url())) mapRequests.push(request.url());
  });
  await page.goto("/");
  await expect(page.locator("#map")).toBeAttached();
  await page.waitForTimeout(1500);
  expect(mapRequests).toEqual([]);

  await page.locator("#map").scrollIntoViewIfNeeded();
  await expect(page.locator("canvas.maplibregl-canvas")).toBeVisible({ timeout: 20_000 });
  expect(mapRequests.length).toBeGreaterThan(0);
});

test("no section is left invisible on the way down the page", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator("#methodology")).toBeAttached();
  const height = await page.evaluate(() => document.documentElement.scrollHeight);
  for (let y = 0; y < height; y += 700) {
    await page.evaluate((top) => window.scrollTo({ top, behavior: "instant" }), y);
    // Computed opacity, not DOM presence: a section can be in the document
    // and still be invisible (the lesson of spec 039). Polled, because the
    // 300ms fade starts late when the main thread is busy starting the map;
    // a section that is stuck never passes.
    await expect
      .poll(
        () =>
          page.evaluate(() =>
            [...document.querySelectorAll<HTMLElement>("[data-reveal]")]
              .filter((el) => {
                const box = el.getBoundingClientRect();
                return box.bottom > 0 && box.top < window.innerHeight && Number(getComputedStyle(el).opacity) < 1;
              })
              .map((el) => el.querySelector("section")?.id ?? "?"),
          ),
        { message: `sections still invisible at scrollY ${y}`, timeout: 4000 },
      )
      .toEqual([]);
  }
});

test("the first screen does not wait on the station data or the extended font", async ({ page }) => {
  const requested: string[] = [];
  page.on("request", (request) => requested.push(request.url().split("/").pop() ?? ""));
  await page.goto("/");
  await expect(page.locator("#overview")).toBeVisible();
  await page.waitForLoadState("networkidle");
  // The large data file loads, but as its own file after the entry bundle.
  expect(requested.some((name) => /^stations-.*\.js$/.test(name))).toBe(true);
  // The HTML as served, not the live DOM: the loader adds its own preload
  // links for a file once something asks for it.
  const html = await (await page.request.get("/")).text();
  expect(html).not.toMatch(/stations-/);
  expect(html).not.toMatch(/InteractiveMap-/);
  expect(html).not.toMatch(/WeatherModelBlock-/);
  expect(html).not.toMatch(/Methodology-/);
  expect(html).not.toMatch(/FlowsSection-/);
  expect(html).not.toMatch(/select-/);
  // One Inter Tight file, preloaded; the 90 KB extended-Latin file is gone.
  expect(html).toMatch(/<link[^>]+rel="preload"[^>]+inter-tight-latin-wght-normal/);
  expect(requested.filter((name) => /latin-ext/.test(name))).toEqual([]);
});

test("dist/_headers pins immutable caching only to exact emitted asset paths", () => {
  const distDir = path.resolve(process.cwd(), "dist");
  const assetsDir = path.join(distDir, "assets");
  const headers = fs.readFileSync(path.join(distDir, "_headers"), "utf8");

  // Parse raw lines without trimming leading spaces so indentation mistakes fail.
  const ruleLines = headers
    .split("\n")
    .filter((line) => line !== "" && !line.startsWith("#"));

  expect(ruleLines.length % 2).toBe(0);
  const rulePaths: string[] = [];
  for (let i = 0; i < ruleLines.length; i += 2) {
    const pathLine = ruleLines[i];
    const headerLine = ruleLines[i + 1];
    expect(pathLine).toMatch(/^\/assets\/[^*:\s#?]+$/);
    expect(headerLine).toBe("  Cache-Control: public, max-age=31536000, immutable");
    rulePaths.push(pathLine);
  }

  const emittedAssets = fs
    .readdirSync(assetsDir, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile() && !entry.name.endsWith(".map"))
    .map((entry) => {
      const rel = path.relative(assetsDir, path.join(entry.parentPath, entry.name)).split(path.sep).join("/");
      return `/assets/${rel}`;
    })
    .sort();

  expect(rulePaths).toEqual(emittedAssets);
  expect(rulePaths.length).toBeGreaterThan(0);
  expect(rulePaths.length).toBeLessThanOrEqual(100);

  // Spec 059: flows.json stays out of the stations chunk.
  const stationChunk = emittedAssets.find((p) => /^\/assets\/stations-.*\.js$/.test(p));
  expect(stationChunk).toBeTruthy();
  const stationSource = fs.readFileSync(path.join(distDir, stationChunk!.slice(1)), "utf8");
  expect(stationSource).not.toContain("networkDailyRebalancing");
});

// Phones. The first version of these charts passed every test above and still
// ran a tooltip 42 px off a 390 px screen, set axis labels on top of one
// another, and swallowed pinch-zoom over every chart.
for (const width of [320, 390, 640, 1280]) {
  test(`at ${width}px no axis label touches its neighbour or leaves the chart`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/");
    const charts = page.locator("main [role='img']:has(svg), main [role='img']:has([data-bar])");
    await expect(charts).toHaveCount(11);
    const found = await charts.evaluateAll((els) => {
      let inspected = 0;
      const problems = els.flatMap((el) => {
        const name = (el.getAttribute("aria-label") ?? "").slice(0, 30);
        const box = el.getBoundingClientRect();
        // x-axis rows: the short strips of absolutely placed labels
        const rows = [...el.querySelectorAll<HTMLElement>("div.relative.mt-2.h-2\\.5")];
        return rows.flatMap((row) => {
          const labels = [...row.querySelectorAll("span")]
            .map((span) => ({ text: span.textContent ?? "", rect: span.getBoundingClientRect() }))
            .filter((label) => label.rect.width > 0)
            .sort((a, b) => a.rect.left - b.rect.left);
          inspected += labels.length;
          const out: string[] = [];
          labels.forEach((label, i) => {
            if (i > 0 && label.rect.left < labels[i - 1].rect.right) {
              out.push(`${name}: "${labels[i - 1].text}" overlaps "${label.text}"`);
            }
            if (label.rect.right > box.right + 1 || label.rect.left < box.left - 1) {
              out.push(`${name}: "${label.text}" leaves the chart`);
            }
          });
          return out;
        });
      });
      return { problems, inspected };
    });
    // Ten charts carry an x axis; a selector that matched none would pass
    // this test without looking at anything.
    expect(found.inspected).toBeGreaterThan(30);
    expect(found.problems).toEqual([]);
  });
}

for (const width of [320, 390]) {
  test(`at ${width}px a tapped tooltip stays on the screen and the page does not scroll sideways`, async ({ browser }) => {
    const context = await browser.newContext({ viewport: { width, height: 844 }, hasTouch: true, isMobile: true });
    const page = await context.newPage();
    await page.goto("/");
    const charts = page.locator("main [role='img']:has(svg)");
    await expect(charts).toHaveCount(10);
    const count = await charts.count();
    for (let i = 0; i < count; i += 1) {
      const surface = charts.nth(i).locator("[style*='touch-action']");
      await surface.scrollIntoViewIfNeeded();
      const box = (await surface.boundingBox())!;
      // left edge, middle, right edge: the tooltip must fit at all three
      for (const f of [0.02, 0.5, 0.98]) {
        await page.touchscreen.tap(box.x + box.width * f, box.y + box.height / 2);
        const tip = charts.nth(i).getByRole("status");
        await expect(tip).toBeVisible();
        const rect = (await tip.boundingBox())!;
        expect(rect.x, `chart ${i} at ${f}`).toBeGreaterThanOrEqual(0);
        expect(rect.x + rect.width, `chart ${i} at ${f}`).toBeLessThanOrEqual(width);
        expect(await page.evaluate(() => document.documentElement.scrollWidth), `chart ${i} at ${f}`).toBeLessThanOrEqual(width);
      }
      // a tap elsewhere puts it away
      await page.locator("h1").first().dispatchEvent("pointerdown");
      await expect(charts.nth(i).getByRole("status")).toHaveCount(0);
    }
    // pinch-zoom is allowed from on top of a chart
    const actions = await page.locator("main [role='img'] [style*='touch-action']").evaluateAll((els) =>
      els.map((el) => getComputedStyle(el).touchAction),
    );
    expect(actions.length).toBeGreaterThan(10);
    for (const action of actions) expect(action).toContain("pinch-zoom");
    await context.close();
  });
}

test("printing shows every section, including ones never scrolled to", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator("[data-reveal='pending']").first()).toBeAttached();
  await page.emulateMedia({ media: "print" });
  const hidden = await page.evaluate(() =>
    [...document.querySelectorAll<HTMLElement>("[data-reveal]")].filter((el) => Number(getComputedStyle(el).opacity) < 1).length,
  );
  expect(hidden).toBe(0);
});

// Spec 055. While a deploy spreads, the host could answer a request for a
// section's file with the home page, and the browser kept that answer.
//
// These tests intercept requests, which bypasses the browser's HTTP cache. So
// they show what the page does (refetch, reload once, stop), not that the
// refetch replaces a cached copy. That was measured separately against a real
// cache in Chromium and WebKit, and is recorded in the spec.
test("a section file answered with the home page is refetched, and the section recovers after one reload", async ({ page }) => {
  let bad = 0;
  let refetches = 0;
  await page.route("**/assets/FlowsSection-*.js", async (route) => {
    const type = route.request().resourceType();
    if (type === "fetch") refetches += 1; // the recovery's own request, past the cache
    // The first answer is what the host sent mid-deploy: HTML, status 200.
    if (bad === 0 && type === "script") {
      bad += 1;
      await route.fulfill({ status: 200, contentType: "text/html; charset=utf-8", body: "<!doctype html><title>home</title>" });
      return;
    }
    await route.continue();
  });
  let loads = 0;
  page.on("load", () => {
    loads += 1;
  });
  await page.goto("/");
  await expect(page.getByText("Filling up on weekday mornings")).toBeVisible({ timeout: 20_000 });
  expect(bad).toBe(1);
  expect(refetches).toBe(1); // a reload alone would reuse a bad cached copy
  expect(loads).toBe(2); // the first load, then exactly one reload
  await expect(page.getByText("Could not load the flows section.")).toHaveCount(0);
});

test("a section file that is really gone reloads the page once, then says so", async ({ page }) => {
  await page.route("**/assets/FlowsSection-*.js", (route) =>
    route.fulfill({ status: 404, contentType: "text/html; charset=utf-8", body: "not found" }),
  );
  let loads = 0;
  page.on("load", () => {
    loads += 1;
  });
  await page.goto("/");
  await expect(page.getByText("Could not load the flows section.")).toBeVisible({ timeout: 20_000 });
  await page.waitForTimeout(2500);
  expect(loads).toBe(2); // no loop
  // still saying so after the reload, with the rest of the page there
  await expect(page.getByText("Could not load the flows section.")).toBeVisible();
  await expect(page.locator("#overview")).toBeVisible();
  await expect(page.locator("main [role='img']:has(svg)").first()).toBeVisible();
});

test("losing the connection never swaps the page for the browser's error page", async ({ page, context }) => {
  await page.goto("/");
  await expect(page.getByText("Filling up on weekday mornings")).toBeVisible({ timeout: 20_000 });
  let loads = 0;
  page.on("load", () => {
    loads += 1;
  });
  await context.setOffline(true);
  // Reaching the map asks for its file, which cannot arrive.
  await page.locator("#map").scrollIntoViewIfNeeded();
  await expect(page.getByText("The map hit an error.")).toBeVisible({ timeout: 20_000 });
  await page.waitForTimeout(2500);
  expect(loads).toBe(0); // no reload: a reload offline would lose the page
  expect(page.url()).toMatch(/^http:\/\/localhost/);
  await expect(page.locator("#overview")).toBeAttached();
  await expect(page.getByText("Filling up on weekday mornings")).toBeAttached();
  await context.setOffline(false);
});

test("the main script answered with a 404 is refetched, and the page appears after one reload", async ({ page }) => {
  let bad = 0;
  let refetches = 0;
  await page.route("**/assets/index-*.js", async (route) => {
    const type = route.request().resourceType();
    if (type === "fetch") refetches += 1;
    if (bad === 0 && type === "script") {
      bad += 1;
      await route.fulfill({ status: 404, contentType: "text/html; charset=utf-8", body: "not found" });
      return;
    }
    await route.continue();
  });
  let loads = 0;
  page.on("load", () => {
    loads += 1;
  });
  await page.goto("/");
  await expect(page.locator("#overview")).toBeVisible({ timeout: 20_000 });
  expect(bad).toBe(1);
  expect(refetches).toBe(1);
  expect(loads).toBe(2);
});
