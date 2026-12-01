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
  // One Inter Tight file, preloaded; the 88 KB extended-Latin file is gone.
  expect(html).toMatch(/<link[^>]+rel="preload"[^>]+inter-tight-latin-wght-normal/);
  expect(requested.filter((name) => /latin-ext/.test(name))).toEqual([]);
});
