import { readFileSync } from "node:fs";
import { expect, test } from "playwright/test";

// Spec 054. Mobi drops seasonal stations from its station list in winter,
// and the map used to drop them with it. It now keeps every station with a
// trip in the last 12 months where Mobi last listed it, as an open circle,
// and its panel says so. Spanish Banks East is the station that prompted the
// spec: listed through July 2026, last trip September 30, 2026, gone from
// the December copy. Repoint this when it leaves the 12-month window (the
// September 2027 data) or comes back on Mobi's list.

const generated = (name: string) =>
  JSON.parse(readFileSync(new URL(`../src/data/generated/${name}`, import.meta.url), "utf-8"));
const meta = generated("meta.json");
const spanishBanks = generated("stations.json").stations.find(
  (s: { id: string }) => s.id === "0801",
);

const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];
const longDate = (iso: string) =>
  `${MONTHS[Number(iso.slice(5, 7)) - 1]} ${Number(iso.slice(8, 10))}, ${iso.slice(0, 4)}`;

test("a shared link to a station Mobi dropped opens it with the note", async ({ page }) => {
  expect(spanishBanks?.offList, "0801 should still be on the map and off Mobi's list").toBeTruthy();
  await page.goto("/?station=0801#map");
  const heading = page.getByRole("heading", { name: "Spanish Banks East" });
  await expect(heading).toBeVisible({ timeout: 30_000 });
  await expect(
    page.getByText(
      `Not on Mobi's station list as of ${longDate(meta.stationList.asOf)}. ` +
        `Last trip ${longDate(spanishBanks.offList.lastTrip)}.`,
    ),
  ).toBeVisible();
  await expect(page.getByText("Trips, last 12 months")).toBeVisible();
  // The link survives the app's own URL rewriting.
  expect(new URL(page.url()).searchParams.get("station")).toBe("0801");
});

test("the map legend explains the open circle", async ({ page }) => {
  await page.goto("/#map");
  // hasText is a case-blind substring, and the methodology mentions "an
  // open circle" too; anchor on the legend line's own start.
  const line = page.locator("p", { hasText: /^Open circle:/ });
  await expect(line).toBeVisible({ timeout: 30_000 });
  await expect(line).toHaveText(
    "Open circle: not on Mobi's current list, shown where Mobi last listed it",
    { useInnerText: true },
  );
});
