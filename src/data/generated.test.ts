// Contract tests: lock the pipeline-generated JSON to the app's expectations.
// If the pipeline changes shape or violates an invariant, this fails in CI
// before anything renders wrong.

import {
  activeStationsCaption,
  airquality,
  cannotPlaceSentence,
  crashContext,
  ebike,
  forecast,
  generatedOpportunities,
  hourly,
  lastCompleteYear,
  listPhrase,
  longDate,
  mapCountSentence,
  meta,
  monthly,
  offListSentence,
  overviewMetrics,
  seasonality,
  spanPhrase,
  dayRangeLabel,
  uncoveredSentence,
  weather,
  yearly,
} from "@/data";
import type { GeneratedStation, Meta, TransitStation } from "@/data/contracts";
import { flows } from "@/data/flows";
import {
  computeTransitCoverage,
  opportunities,
  southernmostDocks,
  stations,
  stationsAll,
  stationsArtifact,
  transitCoverage,
  transitNodes,
} from "@/data/stations";
import { VIEW_H, VIEW_W } from "@/lib/projection";

// A meta artifact with fixed station counts. Every date field differs, so a
// sentence that read its "as of" date from the wrong one would show it.
function metaWith(
  active: number,
  listed: number,
  everSeen: number,
  cannotPlace: string[] = [],
): Meta {
  return {
    ...meta,
    generatedAt: "2031-09-09",
    sourceWindow: { firstMonth: "2017-01", lastMonth: "2031-08" },
    totals: { ...meta.totals, activeStations: active, listedStations: listed, stationsEverSeen: everSeen },
    stationList: {
      asOf: "2031-03-04",
      cannotPlace: cannotPlace.map((name, i) => ({ id: `90${i}0`, name, trips: 10 - i })),
    },
  };
}

describe("station-list sentences on fixed inputs (spec 054)", () => {
  it("counts the stations Mobi dropped, with the date of Mobi's list", () => {
    expect(offListSentence(metaWith(265, 262, 315))).toBe(
      "Today 3 stations are shown that way. The other 262 are on Mobi's list as of March 4, 2031.",
    );
    expect(offListSentence(metaWith(263, 262, 315))).toBe(
      "Today 1 station is shown that way. The other 262 are on Mobi's list as of March 4, 2031.",
    );
    expect(offListSentence(metaWith(262, 262, 315))).toBe(
      "None is shown that way today. All 262 are on Mobi's list as of March 4, 2031.",
    );
    expect(offListSentence(metaWith(1262, 1000, 1315))).toBe(
      "Today 262 stations are shown that way. The other 1,000 are on Mobi's list as of March 4, 2031.",
    );
  });

  it("says how many of the stations ever seen the map shows, and why not the rest", () => {
    expect(mapCountSentence(metaWith(265, 262, 315))).toBe(
      "The map shows 265 of the 315 stations ever seen in the trip files. " +
        "The rest either have no trips in the last 12 months or have no known location.",
    );
    expect(mapCountSentence(metaWith(314, 262, 315))).toBe(
      "The map shows 314 of the 315 stations ever seen in the trip files. " +
        "The other one either has no trips in the last 12 months or has no known location.",
    );
    expect(mapCountSentence(metaWith(315, 262, 315))).toBe(
      "The map shows all 315 stations ever seen in the trip files.",
    );
  });

  it("names the stations it cannot place, in the right number", () => {
    expect(cannotPlaceSentence(metaWith(265, 262, 315))).toBeNull();
    expect(cannotPlaceSentence(metaWith(265, 262, 315, ["Spare Valet Station"]))).toBe(
      "1 station with trips in the last 12 months has no known location and stays off the map: " +
        "Spare Valet Station. No location is estimated.",
    );
    expect(cannotPlaceSentence(metaWith(265, 262, 315, ["A", "B", "C"]))).toBe(
      "3 stations with trips in the last 12 months have no known location and stay off the map: " +
        "A, B and C. No location is estimated.",
    );
    expect(listPhrase([])).toBe("");
    expect(listPhrase(["A"])).toBe("A");
    expect(listPhrase(["A", "B"])).toBe("A and B");
  });
});

describe("the PM2.5 days no source holds, on fixed inputs (spec 056)", () => {
  it("says nothing when every day is covered", () => {
    expect(uncoveredSentence([])).toBeNull();
  });

  it("names one day, one range, and several ranges across a year end", () => {
    expect(uncoveredSentence([{ from: "2026-12-31", to: "2026-12-31" }])).toBe(
      "Readings for December 31, 2026 could not be recovered from any of the province's files, " +
        "so that day is left out.",
    );
    expect(uncoveredSentence([{ from: "2026-12-21", to: "2026-12-31" }])).toBe(
      "Readings for December 21 to December 31, 2026 could not be recovered from any of the " +
        "province's files, so those days are left out.",
    );
    expect(
      uncoveredSentence([
        { from: "2026-02-27", to: "2026-03-01" },
        { from: "2026-12-30", to: "2027-01-02" },
        { from: "2027-07-04", to: "2027-07-04" },
      ]),
    ).toBe(
      "Readings for February 27 to March 1, 2026; December 30, 2026 to January 2, 2027; and " +
        "July 4, 2027 could not be recovered from any of the province's files, so those days are left out.",
    );
    // two single days are two days, and still read as two items
    expect(
      uncoveredSentence([
        { from: "2026-03-01", to: "2026-03-01" },
        { from: "2026-03-03", to: "2026-03-03" },
      ]),
    ).toBe(
      "Readings for March 1, 2026; and March 3, 2026 could not be recovered from any of the " +
        "province's files, so those days are left out.",
    );
    expect(dayRangeLabel({ from: "2028-02-28", to: "2028-03-01" })).toBe("February 28 to March 1, 2028");
  });
});

// Minimal stations for the coverage and southernmost-dock rules.
function dock(id: string, lat: number, lon: number, offList = false): GeneratedStation {
  const base = stationsArtifact.stations[0];
  return {
    ...base,
    id,
    name: `Dock ${id}`,
    lat,
    lon,
    ...(offList
      ? { offList: { lastListed: "2026-07-21", missingSince: "2026-11-30", lastTrip: "2026-09-30" } }
      : { offList: undefined }),
  };
}

describe("a station Mobi dropped is not a dock today (spec 054)", () => {
  // Broadway-City Hall; one dock about 200 m north of it that Mobi has
  // dropped, and the nearest listed dock about 1.1 km north.
  const transit: TransitStation[] = [
    { name: "Broadway - City Hall", line: "Canada Line", area: null, lat: 49.2629, lon: -123.1149 },
  ];

  it("transit coverage measures to the docks Mobi lists", () => {
    const near = dock("9001", 49.2647, -123.1149, true);
    const far = dock("9002", 49.2728, -123.1149);
    const [row] = computeTransitCoverage(transit, [near, far]);
    expect(row.name).toBe("Broadway - City Hall");
    expect(row.nearestDockM).toBeGreaterThan(1000);
    // listed, the near dock would count
    const [listed] = computeTransitCoverage(transit, [{ ...near, offList: undefined }, far]);
    expect(listed.nearestDockM).toBeLessThan(250);
  });

  it("the southernmost docks are docks Mobi lists", () => {
    const docks = [
      dock("9001", 49.2100, -123.10, true), // the southernmost, but dropped
      dock("9002", 49.2200, -123.10),
      dock("9003", 49.2300, -123.10),
      dock("9004", 49.2400, -123.10),
    ];
    expect(southernmostDocks(docks)).toEqual(["Dock 9002", "Dock 9003"]);
    expect(southernmostDocks(docks.map((d) => ({ ...d, offList: undefined })))).toEqual([
      "Dock 9001",
      "Dock 9002",
    ]);
  });
});

describe("generated data contracts", () => {
  it("meta totals are sane", () => {
    expect(meta.totals.trips).toBeGreaterThan(5_000_000);
    expect(meta.totals.activeStations).toBeGreaterThan(200);
    expect(meta.sourceWindow.firstMonth).toBe("2017-01");
    expect(meta.sourceWindow.lastMonth >= "2026-10").toBe(true);
    expect(meta.quality.rowsKept).toBeLessThan(meta.quality.rowsLanded);
  });

  it("monthly series is continuous with no gaps", () => {
    for (let i = 1; i < monthly.length; i += 1) {
      const prev = monthly[i - 1].month;
      const [year, month] = prev.split("-").map(Number);
      const expected =
        month === 12
          ? `${year + 1}-01`
          : `${year}-${String(month + 1).padStart(2, "0")}`;
      expect(monthly[i].month).toBe(expected);
    }
    expect(monthly[0].month).toBe("2017-01");
  });

  it("yearly totals equal the sum of their months", () => {
    const byYear = new Map<number, number>();
    for (const row of monthly) {
      const year = Number(row.month.slice(0, 4));
      byYear.set(year, (byYear.get(year) ?? 0) + row.trips);
    }
    for (const row of yearly) {
      expect(byYear.get(row.year)).toBe(row.trips);
    }
  });

  it("seasonality rows have 12 month slots", () => {
    for (const row of seasonality) {
      expect(row.tripsByMonth).toHaveLength(12);
    }
  });

  it("every station has valid coordinates and a consistent connector score", () => {
    for (const s of stationsArtifact.stations) {
      expect(s.lat).toBeGreaterThan(49.1);
      expect(s.lat).toBeLessThan(49.4);
      expect(s.lon).toBeGreaterThan(-123.3);
      expect(s.lon).toBeLessThan(-123.0);
      expect(s.connector.score).toBeGreaterThanOrEqual(0);
      expect(s.connector.score).toBeLessThanOrEqual(100);
      const c = s.connector.components;
      const recomputed = Math.round(
        0.3 * c.transitProximity +
          0.25 * c.tripVolume +
          0.2 * c.commutePattern +
          0.1 * c.ebikeShare +
          0.15 * c.destinationDiversity,
      );
      expect(Math.abs(recomputed - s.connector.score)).toBeLessThanOrEqual(1);
    }
  });

  it("stations Mobi dropped stay on the map with dates that make sense (spec 054)", () => {
    const offList = stationsArtifact.stations.filter((s) => s.offList);
    // the window the station statistics use: 12 months ending at lastMonth
    const [y, m] = meta.sourceWindow.lastMonth.split("-").map(Number);
    const windowStart = m === 12 ? `${y}-01` : `${y - 1}-${String(m + 1).padStart(2, "0")}`;
    for (const s of offList) {
      const o = s.offList!;
      for (const d of [o.lastListed, o.missingSince, o.lastTrip]) {
        expect(d).toMatch(/^\d{4}-\d{2}-\d{2}$/);
      }
      expect(o.missingSince > o.lastListed).toBe(true);
      // still Mobi's list only as of the newest copy
      expect(o.missingSince <= meta.stationList.asOf).toBe(true);
      expect(o.lastTrip.slice(0, 7) >= windowStart).toBe(true);
      expect(o.lastTrip.slice(0, 7) <= meta.sourceWindow.lastMonth).toBe(true);
      // where Mobi last listed it, inside the service area
      expect(s.lat).toBeGreaterThan(49.19);
      expect(s.lat).toBeLessThan(49.32);
      expect(s.lon).toBeGreaterThan(-123.27);
      expect(s.lon).toBeLessThan(-123.02);
      expect(s.trailing12.trips).toBeGreaterThan(0);
    }
    // a listed station carries nothing extra
    for (const s of stationsArtifact.stations.filter((x) => !x.offList)) {
      expect(Object.keys(s)).not.toContain("offList");
    }
  });

  it("station counts in meta agree with the station artifact (spec 054)", () => {
    const { totals, stationList } = meta;
    expect(totals.activeStations).toBe(stationsArtifact.stations.length);
    expect(totals.listedStations).toBe(
      stationsArtifact.stations.filter((s) => !s.offList).length,
    );
    expect(totals.stationsEverSeen).toBeGreaterThanOrEqual(
      totals.activeStations + stationList.cannotPlace.length,
    );
    const ids = new Set(stationsArtifact.stations.map((s) => s.id));
    for (const s of stationList.cannotPlace) {
      expect(ids.has(s.id)).toBe(false);
      expect(s.name.length).toBeGreaterThan(0);
      expect(s.trips).toBeGreaterThan(0);
    }
    expect(stationList.asOf).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });

  it("the Active stations card counts the map and says how many Mobi dropped", () => {
    const card = overviewMetrics.find((metric) => metric.id === "active-stations")!;
    const { activeStations, listedStations } = meta.totals;
    expect(card.value).toBe(String(activeStations));
    expect(card.caption).toBe(activeStationsCaption(activeStations, listedStations));
    expect(card.context).toBe(`${listedStations} on Mobi's current list`);
    const off = activeStations - listedStations;
    if (off > 1) {
      expect(card.caption).toContain(
        `${listedStations} are on Mobi's current list. ${off} are not, and are shown where Mobi last listed them.`,
      );
    }
    // fixed inputs, so the wording is tested rather than mirrored
    expect(activeStationsCaption(265, 262)).toBe(
      "Stations with trips in the last 12 months and a known location. " +
        "262 are on Mobi's current list. 3 are not, and are shown where Mobi last listed them.",
    );
    expect(activeStationsCaption(263, 262)).toBe(
      "Stations with trips in the last 12 months and a known location. " +
        "262 are on Mobi's current list. 1 is not, and is shown where Mobi last listed it.",
    );
    expect(activeStationsCaption(262, 262)).toBe(
      "Stations with trips in the last 12 months and a known location. " +
        "All are on Mobi's current list.",
    );
    expect(longDate("2026-07-08")).toBe("July 8, 2026");
  });

  it("weather bands are ordered, ambient-plausible, and rise with temperature", () => {
    const bands = weather.map((w) => w.tempBandC);
    expect([...bands].sort((a, b) => a - b)).toEqual(bands);
    // EC ambient means for Vancouver, not bike-sensor fantasy values
    expect(Math.min(...bands)).toBeGreaterThanOrEqual(-15);
    expect(Math.max(...bands)).toBeLessThanOrEqual(28);
    for (const w of weather) expect(w.tripsPerDay).toBeGreaterThan(0);
    // warmest band should out-ride the coldest
    const byTemp = [...weather].sort((a, b) => a.tempBandC - b.tempBandC);
    expect(byTemp[byTemp.length - 1].tripsPerDay).toBeGreaterThan(byTemp[0].tripsPerDay);
  });

  it("opportunities cite evidence and resolve to stations", () => {
    expect(generatedOpportunities.length).toBeGreaterThan(0);
    expect(generatedOpportunities.length).toBeLessThanOrEqual(8);
    const ids = new Set(stationsArtifact.stations.map((s) => s.id));
    for (const o of generatedOpportunities) {
      expect(ids.has(o.stationId)).toBe(true);
      expect(Object.keys(o.evidence).length).toBeGreaterThan(0);
    }
    for (const o of opportunities) {
      expect(o.reason.length).toBeGreaterThan(20);
    }
  });

  it("air quality artifact holds the smoke-rule contract", () => {
    expect(airquality.smokeThresholdUgM3).toBe(25);
    expect(airquality.primaryStation).toBe("Vancouver Clark Drive");
    expect(airquality.corroboratingStation).toBe("Burnaby Kensington Park");
    // coverage spans the trip archive and the verified/unverified split is real
    expect(airquality.coverage.firstDay! <= "2017-01-31").toBe(true);
    expect(airquality.verifiedThrough >= "2024-12-31").toBe(true);
    // days no source holds (spec 056): ordered, well-formed ranges
    expect(Array.isArray(airquality.uncovered)).toBe(true);
    for (const [i, range] of airquality.uncovered.entries()) {
      expect(range.from <= range.to).toBe(true);
      if (i > 0) expect(airquality.uncovered[i - 1].to < range.from).toBe(true);
    }
    // the known 2017 and 2020 events register; totals stay plausible
    const eventYears = airquality.events.map((e) => e.year);
    expect(eventYears).toContain(2017);
    expect(eventYears).toContain(2020);
    expect(airquality.smokeDayCount).toBeGreaterThanOrEqual(5);
    expect(airquality.smokeDayCount).toBeLessThanOrEqual(200);
    // the chapter's chart window: continuous dates, several smoke days
    const sept = airquality.sept2020;
    expect(sept.length).toBeGreaterThanOrEqual(30);
    expect(sept.filter((d) => d.smoke).length).toBeGreaterThanOrEqual(5);
    for (const day of sept) {
      expect(day.date >= "2020-08-24" && day.date <= "2020-10-04").toBe(true);
      expect(day.trips).toBeGreaterThan(0);
      expect(day.pm25).toBeGreaterThanOrEqual(0);
    }
    if (airquality.avgSmokeDayDropPct !== null) {
      expect(Math.abs(airquality.avgSmokeDayDropPct)).toBeLessThan(60);
    }
    if (airquality.medianSmokeDayDropPct !== null) {
      expect(Math.abs(airquality.medianSmokeDayDropPct)).toBeLessThan(60);
    }
    // licence pinned as a literal (the Methodology test is self-referential
    // by design, so the exact wording must be locked here): the dash is
    // U+2013 and the title's separator is a plain hyphen, both verbatim.
    expect(airquality.licence.attribution).toBe(
      "Contains information licensed under the Open Government Licence – British Columbia.",
    );
    expect(airquality.licence.name).toBe("Open Government Licence - British Columbia");
    expect(airquality.source.catalogueRecord).toMatch(/^https:\/\/catalogue\.data\.gov\.bc\.ca\//);
  });

  it("window span labels derive from the source window", () => {
    // fixed inputs, so this tests the words rather than mirroring the data
    expect(spanPhrase("2017-01", "2026-06")).toBe("nine and a half years");
    expect(spanPhrase("2017-01", "2026-12")).toBe("ten years");
    expect(spanPhrase("2017-01", "2027-03")).toBe("ten years");
    expect(spanPhrase("2017-01", "2027-06")).toBe("ten and a half years");
  });

  it("crash context accounting closes and publishes no rate", () => {
    const { city, accounting, byStation, vintage } = crashContext;
    // the invariant: located crashes are either near a dock or near none
    expect(city.crashesWithCoordinates).toBe(
      accounting.matchedUniqueCrashes + accounting.nearNoStationCrashes,
    );
    // catchments overlap, so assignments exceed unique crashes by design
    expect(accounting.stationAssignments).toBeGreaterThanOrEqual(
      accounting.matchedUniqueCrashes,
    );
    expect(
      Object.values(byStation).reduce((sum, s) => sum + s.crashes, 0),
    ).toBe(accounting.stationAssignments);
    // rows are weighted, so crashes >= rows
    expect(city.crashes).toBeGreaterThanOrEqual(city.rows);
    expect(city.casualtyCrashes + city.propertyDamageOnlyCrashes).toBe(city.crashes);
    expect(city.crashesWithCoordinates + city.crashesWithoutCoordinates).toBe(city.crashes);
    // every station in the artifact is a station the app renders, and zeros
    // are explicit rather than missing
    // set equality both ways: a regenerated artifact that drops stations must
    // fail here rather than silently blanking their panel block
    const ids = new Set(stationsArtifact.stations.map((s) => s.id));
    expect(new Set(Object.keys(byStation))).toEqual(ids);
    for (const entry of Object.values(byStation)) {
      expect(entry.crashes).toBeGreaterThanOrEqual(entry.casualtyCrashes);
    }
    expect(Object.values(byStation).some((s) => s.crashes === 0)).toBe(true);
    // the radius is defended with numbers, not an assertion
    expect(crashContext.radiusSensitivity.map((r) => r.radiusM)).toContain(
      crashContext.radiusM,
    );
    // no per-trip rate anywhere: scan the WHOLE artifact, mirroring the
    // pytest gate. The old check only scanned byStation, whose two fixed
    // keys meant it could never fail.
    expect(JSON.stringify(crashContext)).not.toMatch(
      /per100k|crashRate|ratePer|departure/i,
    );
    expect(city.medianStationCrashes).toBeGreaterThanOrEqual(0);
    expect(vintage.revisable).toBe(true);
    expect(crashContext.licence.attribution).toBe(
      "Contains information licensed under ICBC\u2019s Open Data Licence.",
    );
  });

  it("transit coverage split matches the copy that cites it", () => {
    // The Coverage view and Personal Requests claim a binary split: every
    // rapid-transit station either has a dock within ~250 m or none within
    // 1 km. If Mobi ever adds a dock in the middle ground, this fails and
    // the prose gets reviewed.
    expect(transitCoverage).toHaveLength(20);
    for (const t of transitCoverage) {
      expect(t.nearestDockM <= 250 || t.nearestDockM > 1000).toBe(true);
    }
    const uncovered = transitCoverage.filter((t) => t.nearestDockM > 1000);
    expect(uncovered.length).toBeGreaterThan(0);
    expect(uncovered.map((t) => t.name)).toContain("Joyce - Collingwood");
  });

  it("adapters produce the shapes the components render", () => {
    expect(stations).toHaveLength(40);
    expect(stationsAll.length).toBe(stationsArtifact.stations.length);
    for (const s of stationsAll) {
      expect(s.x).toBeGreaterThanOrEqual(0);
      expect(s.x).toBeLessThanOrEqual(VIEW_W);
      expect(s.y).toBeGreaterThanOrEqual(0);
      expect(s.y).toBeLessThanOrEqual(VIEW_H);
      expect(s.trend.length).toBeGreaterThan(0);
    }
    // the adapter carries each station's list status and 12-month total as
    // the artifact gives them (spec 054)
    stationsArtifact.stations.forEach((raw, i) => {
      expect(stationsAll[i].id).toBe(raw.id);
      expect(stationsAll[i].offList).toEqual(raw.offList);
      expect(stationsAll[i].trailing12Trips).toBe(raw.trailing12.trips);
    });
    // 22 CoV platform rows collapse to 20 unique stations (Waterfront and
    // Commercial-Broadway appear once per line in the source)
    expect(transitNodes).toHaveLength(20);
    expect(overviewMetrics).toHaveLength(4);
  });

  it("ebike artifact and leisure shares are plausible", () => {
    expect(ebike.compare.ebike.trips).toBeGreaterThan(100_000);
    expect(ebike.compare.classic.trips).toBeGreaterThan(ebike.compare.ebike.trips / 10);
    expect(ebike.compare.ebike.medianSpeedKmh).toBeGreaterThan(
      ebike.compare.classic.medianSpeedKmh,
    );
    expect(ebike.purpose.leisureSharePct).toBeGreaterThan(3);
    expect(ebike.purpose.leisureSharePct).toBeLessThan(60);
    const classified = stationsArtifact.stations.filter(
      (s) => s.leisureSharePct !== null,
    );
    expect(classified.length).toBeGreaterThan(200);
    for (const s of classified) {
      expect(s.leisureSharePct).toBeGreaterThanOrEqual(0);
      expect(s.leisureSharePct).toBeLessThanOrEqual(100);
    }
  });

  it("flows artifact is consistent with the station set", () => {
    expect(flows.networkDailyRebalancing).toBeGreaterThan(50);
    expect(flows.weekdayCount).toBeGreaterThan(200);
    expect(flows.weekendCount).toBeGreaterThan(80);
    const ids = new Set(stationsArtifact.stations.map((s) => s.id));
    expect(flows.stations.length).toBe(stationsArtifact.stations.length);
    for (const s of flows.stations) {
      expect(ids.has(s.id)).toBe(true);
      for (const profile of [s.weekday, s.weekend]) {
        expect(profile.dep).toHaveLength(24);
        expect(profile.ret).toHaveLength(24);
      }
    }
    // network-wide, every departure eventually returns somewhere: totals
    // should be within a few percent (one-sided trips create the gap)
    const dep = flows.stations.reduce(
      (sum, s) => sum + s.weekday.dep.concat(s.weekend.dep).reduce((a, b) => a + b, 0),
      0,
    );
    const ret = flows.stations.reduce(
      (sum, s) => sum + s.weekday.ret.concat(s.weekend.ret).reduce((a, b) => a + b, 0),
      0,
    );
    expect(Math.abs(dep - ret) / dep).toBeLessThan(0.05);
  });

  it("forecast modelCard contains droppedDays breakdown with consistent counts", () => {
    const dd = forecast.modelCard.droppedDays;
    expect(dd.total).toBe(dd.beforeHoldout + dd.inHoldout);
    const perYearSum = Object.values(dd.perYear).reduce((a, b) => a + b, 0);
    expect(perYearSum).toBe(dd.total);
    // The years before the holdout carry the bulk (2020 alone lost 117 days)
    expect(dd.beforeHoldout).toBeGreaterThan(dd.inHoldout);
    // Total should be roughly 178 ± 20 (stable within a pipeline run)
    expect(dd.total).toBeGreaterThan(100);
    expect(dd.total).toBeLessThan(300);
  });

  it("forecast is graded each year by a model trained only on earlier years", () => {
    const ev = forecast.modelCard.evaluation;
    // the complete-year rule is the same one the rest of the site uses
    expect(ev.lastMonth).toBe(meta.sourceWindow.lastMonth);
    expect(ev.lastCompleteYear).toBe(lastCompleteYear);
    expect(ev.lastCompleteYear).toBe(Number(ev.lastMonth.slice(0, 4)) - 1);
    expect(forecast.modelCard.gridReferenceYear).toBe(ev.lastCompleteYear);

    const firstYear = Number(ev.holdoutStart.slice(0, 4));
    expect(ev.holdoutStart).toBe(`${firstYear}-01-01`);
    expect(ev.years.map((r) => r.year)).toEqual(
      Array.from({ length: Number(ev.lastMonth.slice(0, 4)) - firstYear + 1 }, (_, i) => firstYear + i),
    );
    for (const r of ev.years) {
      const [trainFrom, trainTo] = r.trainRange.split(" to ");
      const [scoredFrom, scoredTo] = r.scoredRange.split(" to ");
      expect(trainFrom).toBe("2017-01-01");
      expect(trainTo < `${r.year}-01-01`).toBe(true);
      expect(Number(trainTo.slice(0, 4))).toBe(r.year - 1);
      expect(scoredFrom.slice(0, 4)).toBe(String(r.year));
      expect(scoredTo.slice(0, 4)).toBe(String(r.year));
      expect(r.nScored).toBeGreaterThan(0);
    }
    // each later model trains on everything the one before it saw, and more
    for (let i = 1; i < ev.years.length; i += 1) {
      expect(ev.years[i].nTrain).toBeGreaterThan(ev.years[i - 1].nTrain);
    }
    expect(ev.years.reduce((sum, r) => sum + r.nScored, 0)).toBe(ev.holdout.n);

    // the last-12-months window is the 12 calendar months ending at lastMonth
    const [winFrom, winTo] = ev.last12Months.range.split(" to ");
    const [y, m] = ev.lastMonth.split("-").map(Number);
    const startMonth = m === 12 ? `${y}-01` : `${y - 1}-${String(m + 1).padStart(2, "0")}`;
    expect(winFrom).toBe(`${startMonth}-01`);
    expect(winTo.slice(0, 7)).toBe(ev.lastMonth);
    expect(ev.holdout.range.split(" to ")[1]).toBe(winTo);
    expect(ev.last12Months.n).toBeLessThanOrEqual(ev.holdout.n);

    // ship gate over the whole holdout (pytest enforces it too); the
    // last-12-months window is reported, not gated
    expect(ev.holdout.model.mae).toBeLessThan(ev.holdout.yardsticks.multiYearAverage.mae);
    expect(ev.holdout.model.mae).toBeLessThan(ev.holdout.yardsticks.sameMonthLastYear.mae);
    expect(ev.holdout.model.r2).toBeGreaterThan(0);
    for (const score of [ev.holdout, ev.last12Months, ...ev.years.map((row) => row.score)]) {
      expect(score.model.r2).toBeLessThanOrEqual(1);
      expect(Number.isInteger(score.model.bias)).toBe(true);
      expect(score.n).toBeGreaterThan(0);
    }
    // each scored year carries its own score, and the years add up to the holdout
    expect(ev.years.map((row) => row.score.n)).toEqual(ev.years.map((row) => row.nScored));
    expect(ev.years.reduce((sum, row) => sum + row.score.n, 0)).toBe(ev.holdout.n);
  });

  it("total generated payload stays inside the size budget", () => {
    // artifacts are written compact, so re-stringifying reproduces file size
    const artifacts: unknown[] = [
      meta, yearly, monthly, seasonality, hourly, weather,
      stationsArtifact, generatedOpportunities, flows, ebike, airquality, crashContext,
    ];
    const total = artifacts.reduce(
      (sum: number, artifact) => sum + JSON.stringify(artifact).length,
      0,
    );
    expect(total).toBeLessThan(400_000);
  });
});
