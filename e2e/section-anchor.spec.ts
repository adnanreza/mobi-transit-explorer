import { expect, test } from "playwright/test";

// A link from another site to a section (the portfolio's "Open the live map"
// points at /#map) must land on that section. Before the fix the browser
// looked for the fragment before React rendered it and the page opened at
// the top, 9,900px above the map. Measured against the production bundle,
// because the sections above the map only reach their real heights there.
for (const id of ["map", "flows", "methodology"]) {
  test(`arriving at /#${id} lands on that section`, async ({ page }) => {
    await page.goto(`/#${id}`);
    const section = page.locator(`#${id}`);
    await expect(section).toBeVisible();
    // The heading sits just under the sticky header, not thousands of pixels below.
    await expect
      .poll(async () => Math.round((await section.boundingBox())?.y ?? Infinity), { timeout: 10_000 })
      .toBeLessThan(200);
    const top = (await section.boundingBox())!.y;
    expect(top).toBeGreaterThanOrEqual(-5);
    expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(1000);
  });
}

test("the reader's own scroll ends the pinning", async ({ page }) => {
  await page.goto("/#map");
  await expect
    .poll(async () => Math.round((await page.locator("#map").boundingBox())?.y ?? Infinity))
    .toBeLessThan(200);
  await page.mouse.wheel(0, -1500);
  await page.waitForTimeout(300);
  // Something above resizes after the reader has scrolled, as a late chart
  // would. Without the stop, the pinning would answer it by jumping back.
  await page.evaluate(() => document.body.prepend(Object.assign(document.createElement("div"), { style: "height:400px" })));
  await page.waitForTimeout(900);
  // Still where the reader scrolled to, not dragged back to the map.
  expect((await page.locator("#map").boundingBox())!.y).toBeGreaterThan(900);
});

test("the station legend names the dot it draws, in both themes", async ({ page }) => {
  await page.goto("/#map");
  // innerText, not textContent: both words are in the DOM and CSS shows one.
  const legend = page.locator("p", { hasText: "Canada Line station" });
  await expect(legend).toBeVisible({ timeout: 30_000 });
  await expect(legend).toHaveText("Dark dot: SkyTrain / Canada Line station", { useInnerText: true });
  await page.getByRole("button", { name: "Dark theme" }).click();
  await expect(legend).toHaveText("Light dot: SkyTrain / Canada Line station", { useInnerText: true });
});
