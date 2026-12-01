import { readFileSync } from "node:fs";
import { expect, test, type Page } from "playwright/test";

// Spec 054. Mobi's station list holds only the stations it runs today, and
// the map used to drop a station as soon as Mobi took it off the list. It now
// keeps every station with a trip in the last 12 months where Mobi last
// listed it, as an open circle, and its panel says so. Spanish Banks East is
// the station that prompted the spec. The tests that need a dropped station
// use it while it is one, any other dropped station after that, and skip,
// with a reason, once the built site shows none.

type Station = {
  id: string;
  name: string;
  lat: number;
  lon: number;
  offList?: { lastListed: string; missingSince: string; lastTrip: string };
};

const generated = (name: string) =>
  JSON.parse(readFileSync(new URL(`../src/data/generated/${name}`, import.meta.url), "utf-8"));
const meta = generated("meta.json");
const stations: Station[] = generated("stations.json").stations;
const dropped =
  stations.find((s) => s.id === "0801" && s.offList) ?? stations.find((s) => s.offList);

const NONE_DROPPED = "the built site shows no station off Mobi's list";

const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];
const longDate = (iso: string) =>
  `${MONTHS[Number(iso.slice(5, 7)) - 1]} ${Number(iso.slice(8, 10))}, ${iso.slice(0, 4)}`;

function metresBetween(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const rad = (deg: number) => (deg * Math.PI) / 180;
  const a =
    Math.sin(rad(lat2 - lat1) / 2) ** 2 +
    Math.cos(rad(lat1)) * Math.cos(rad(lat2)) * Math.sin(rad(lon2 - lon1) / 2) ** 2;
  return 2 * 6371000 * Math.asin(Math.sqrt(a));
}

/** Whether the built site draws an open circle, read from the page: the
 * overview's Active stations caption says how many are off Mobi's list. */
async function siteShowsDroppedStations(page: Page): Promise<boolean> {
  await page.goto("/");
  const caption = page.getByText(/^Stations with trips in the last 12 months and a known location\./);
  await expect(caption).toBeVisible({ timeout: 30_000 });
  return !(await caption.innerText()).includes("All are on Mobi's current list.");
}

test("a shared link to a station Mobi dropped opens it with the note", async ({ page }) => {
  test.skip(!(await siteShowsDroppedStations(page)), NONE_DROPPED);
  expect(dropped, "the page shows a dropped station but stations.json has none; rebuild").toBeTruthy();
  const station = dropped!;

  await page.goto(`/?station=${station.id}#map`);
  const heading = page.getByRole("heading", { name: station.name });
  await expect(heading).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("Off Mobi's current list")).toBeVisible();
  await expect(
    page.getByText(
      `Not on Mobi's station list as of ${longDate(meta.stationList.asOf)}. ` +
        `Last trip ${longDate(station.offList!.lastTrip)}.`,
    ),
  ).toBeVisible();
  await expect(page.getByText("Trips, last 12 months")).toBeVisible();
  // The link survives the app's own URL rewriting.
  expect(new URL(page.url()).searchParams.get("station")).toBe(station.id);
});

test("the map legend explains the open circle, in the coverage view too", async ({ page }) => {
  test.skip(!(await siteShowsDroppedStations(page)), NONE_DROPPED);
  const expected = "Open circle: not on Mobi's current list, shown where Mobi last listed it";

  for (const url of ["/#map", "/?color=coverage#map"]) {
    await page.goto(url);
    // hasText is a case-blind substring, and the methodology mentions "an
    // open circle" too; anchor on the legend line's own start.
    const line = page.locator("p", { hasText: /^Open circle:/ });
    await expect(line, url).toBeVisible({ timeout: 30_000 });
    await expect(line, url).toHaveText(expected, { useInnerText: true });
  }
  // the coverage legend still has its own lines beside it
  await expect(page.getByText("Missing: no Mobi dock within 1 km")).toBeVisible();
});

test("a shared link starts the map on its station", async ({ page }) => {
  // Spanish Banks East is about 7 km west of the default centre. If it has
  // left the map, use the station farthest from that centre instead.
  const farthest = [...stations].sort(
    (a, b) => metresBetween(49.269, -123.125, b.lat, b.lon) - metresBetween(49.269, -123.125, a.lat, a.lon),
  )[0];
  const station = stations.find((s) => s.id === "0801") ?? farthest;
  expect(metresBetween(49.269, -123.125, station.lat, station.lon)).toBeGreaterThan(2_000);

  await page.goto(`/?station=${station.id}#map`);
  await expect(page.getByRole("heading", { name: station.name })).toBeVisible({ timeout: 30_000 });
  // The map writes its centre on its container once it has loaded.
  const map = page.locator("[data-center]");
  await expect(map).toHaveCount(1, { timeout: 30_000 });
  const [lng, lat] = (await map.getAttribute("data-center"))!.split(",").map(Number);
  expect(metresBetween(lat, lng, station.lat, station.lon)).toBeLessThan(300);
});
