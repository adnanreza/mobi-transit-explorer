// The import path for the light app data: everything the first screens need.
// Canonical data is the pipeline-generated JSON in ./generated. The two large
// artifacts (stations and flows) and everything derived from them live in
// ./stations, which the sections that need them load after first paint.

import type {
  AirQualityArtifact,
  CrashContextArtifact,
  EbikeArtifact,
  ForecastArtifact,
  GeneratedOpportunity,
  HourlyRow,
  Meta,
  MonthlyRow,
  SeasonalityRow,
  WeatherRow,
  YearlyRow,
} from "@/data/contracts";
import type { OverviewMetric } from "@/types";
import metaJson from "@/data/generated/meta.json";
import yearlyJson from "@/data/generated/yearly.json";
import monthlyJson from "@/data/generated/monthly.json";
import seasonalityJson from "@/data/generated/seasonality.json";
import hourlyJson from "@/data/generated/hourly.json";
import weatherJson from "@/data/generated/weather.json";
import opportunitiesJson from "@/data/generated/opportunities.json";
import forecastJson from "@/data/generated/forecast.json";
import ebikeJson from "@/data/generated/ebike.json";
import airqualityJson from "@/data/generated/airquality.json";
import crashContextJson from "@/data/generated/crashcontext.json";

export const meta = metaJson as Meta;
export const yearly = yearlyJson as YearlyRow[];
export const monthly = monthlyJson as MonthlyRow[];
export const seasonality = seasonalityJson as SeasonalityRow[];
export const hourly = hourlyJson as HourlyRow[];
export const weather = weatherJson as WeatherRow[];
export const generatedOpportunities =
  opportunitiesJson as unknown as GeneratedOpportunity[];
export const forecast = forecastJson as unknown as ForecastArtifact;
export const ebike = ebikeJson as EbikeArtifact;
export const airquality = airqualityJson as AirQualityArtifact;
export const crashContext = crashContextJson as CrashContextArtifact;

export const lastCompleteYear = Math.max(
  ...yearly.filter((y) => `${y.year}` !== meta.sourceWindow.lastMonth.slice(0, 4)).map((y) => y.year),
);

// Window labels for prose, derived from the source window so monthly data
// updates never leave stale copy behind ("as of May 2026" hardcoded in five
// places was the lesson of the first live update).
const MONTH_NAMES = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

/** "2026-10" -> "October 2026" */
export function monthYearLabel(month: string): string {
  const name = MONTH_NAMES[Number(month.slice(5, 7)) - 1] ?? month;
  return `${name} ${month.slice(0, 4)}`;
}

/** "2026-07-08" -> "July 8, 2026". Formatted from the string, never through
 * Date(): an ISO date parsed as UTC can render as the previous day in
 * Vancouver. */
export function longDate(iso: string): string {
  return `${MONTH_NAMES[Number(iso.slice(5, 7)) - 1]} ${Number(iso.slice(8, 10))}, ${iso.slice(0, 4)}`;
}

/** "2025-11-01 to 2026-10-31" -> "November 2025 to October 2026" */
export function monthRangeLabel(range: string): string {
  const [from, to] = range.split(" to ");
  return `${monthYearLabel(from.slice(0, 7))} to ${monthYearLabel(to.slice(0, 7))}`;
}

/** The last year a forecast model was trained on, from "2017-01-01 to 2024-12-31". */
export function trainedThroughYear(trainRange: string): number {
  return Number(trainRange.split(" to ")[1].slice(0, 4));
}

/** "2017–2026" */
export const sourceYearRange = `${meta.sourceWindow.firstMonth.slice(0, 4)}–${meta.sourceWindow.lastMonth.slice(0, 4)}`;

/** "June 2026" */
export const asOfLabel = monthYearLabel(meta.sourceWindow.lastMonth);

/** "2017–2026, as of June 2026" */
export const windowLabel = `${sourceYearRange}, as of ${asOfLabel}`;

// "nine and a half years", floored to the half year. Prose said this by hand
// in four places and would have quietly read wrong from January 2027 on.
const SPAN_WORDS = [
  "zero", "one", "two", "three", "four", "five", "six", "seven", "eight",
  "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen",
];

/** Inclusive window span in words ("nine and a half years"), floored to the
 * half year. Exported for its unit tests; prose uses the derived consts. */
export function spanPhrase(firstMonth: string, lastMonth: string): string {
  const months =
    (Number(lastMonth.slice(0, 4)) - Number(firstMonth.slice(0, 4))) * 12 +
    Number(lastMonth.slice(5, 7)) - Number(firstMonth.slice(5, 7)) + 1;
  const years = Math.floor(months / 12);
  const word = SPAN_WORDS[years] ?? `${years}`;
  return months % 12 >= 6 ? `${word} and a half years` : `${word} years`;
}

/** "nine and a half years" */
export const sourceSpanLabel = spanPhrase(
  meta.sourceWindow.firstMonth,
  meta.sourceWindow.lastMonth,
);

/** "nine years" — completed years only, for prose that counts whole years */
export const sourceSpanYearsLabel = sourceSpanLabel.replace(" and a half", "");

/** "Nine years" — for headings, nav labels, and sentence starts */
export const sourceSpanYearsTitle =
  sourceSpanYearsLabel[0].toUpperCase() + sourceSpanYearsLabel.slice(1);

// --- the station list (spec 054)
// Sentences the methodology prints about Mobi's station list. Each takes the
// meta artifact whole and is tested on fixed inputs (none, one, several), so
// the wording is checked rather than mirrored and the component only places
// them.

const formatCount = (value: number) => value.toLocaleString("en-CA");

/** "A, B and C" */
export function listPhrase(items: string[]): string {
  return items.length <= 1
    ? items.join("")
    : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
}

/** How many stations on the map Mobi no longer lists, and the date of the
 * newest copy of Mobi's list the pipeline holds (stationList.asOf). */
export function offListSentence(m: Meta): string {
  const { activeStations, listedStations } = m.totals;
  const off = activeStations - listedStations;
  const asOf = longDate(m.stationList.asOf);
  const listed = formatCount(listedStations);
  if (off <= 0) return `None is shown that way today. All ${listed} are on Mobi's list as of ${asOf}.`;
  const shown =
    off === 1 ? "Today 1 station is shown that way." : `Today ${formatCount(off)} stations are shown that way.`;
  const rest =
    listedStations === 1
      ? `The other 1 is on Mobi's list as of ${asOf}.`
      : `The other ${listed} are on Mobi's list as of ${asOf}.`;
  return `${shown} ${rest}`;
}

/** How many of the stations ever seen in the trip files the map shows, and
 * why the rest are not on it. */
export function mapCountSentence(m: Meta): string {
  const { activeStations: shown, stationsEverSeen: ever } = m.totals;
  const rest = ever - shown;
  if (rest <= 0) return `The map shows all ${formatCount(ever)} stations ever seen in the trip files.`;
  const why =
    rest === 1
      ? "The other one either has no trips in the last 12 months or has no known location."
      : "The rest either have no trips in the last 12 months or have no known location.";
  return `The map shows ${formatCount(shown)} of the ${formatCount(ever)} stations ever seen in the trip files. ${why}`;
}

/** The stations with recent trips that nothing locates, by name; null when
 * there are none. */
export function cannotPlaceSentence(m: Meta): string | null {
  const names = m.stationList.cannotPlace.map((s) => s.name);
  if (names.length === 0) return null;
  const subject =
    names.length === 1
      ? "1 station with trips in the last 12 months has no known location and stays off the map"
      : `${formatCount(names.length)} stations with trips in the last 12 months have no known location and stay off the map`;
  return `${subject}: ${listPhrase(names)}. No location is estimated.`;
}

// --- air quality (spec 056)

/** Whole days from one ISO date to another, counted from the strings so no
 * time zone can shift them. */
function daysBetween(from: string, to: string): number {
  const utc = (iso: string) =>
    Date.UTC(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1, Number(iso.slice(8, 10)));
  return Math.round((utc(to) - utc(from)) / 86_400_000);
}

/** "December 31, 2026", "December 21 to December 31, 2026" or
 * "December 30, 2026 to January 2, 2027" */
export function dayRangeLabel(range: { from: string; to: string }): string {
  if (range.from === range.to) return longDate(range.from);
  const from = longDate(range.from);
  return range.from.slice(0, 4) === range.to.slice(0, 4)
    ? `${from.slice(0, from.lastIndexOf(","))} to ${longDate(range.to)}`
    : `${from} to ${longDate(range.to)}`;
}

/** The days of PM2.5 readings that no file in the province's archive still
 * holds; null when there are none, which is the normal case. Ranges are
 * joined with semicolons, since each label already carries commas. */
export function uncoveredSentence(ranges: { from: string; to: string }[]): string | null {
  if (ranges.length === 0) return null;
  const days = ranges.reduce((sum, r) => sum + daysBetween(r.from, r.to) + 1, 0);
  const labels = ranges.map(dayRangeLabel);
  const list =
    labels.length === 1 ? labels[0] : `${labels.slice(0, -1).join("; ")}; and ${labels[labels.length - 1]}`;
  return (
    `Readings for ${list} could not be recovered from any of the province's files, ` +
    `so ${days === 1 ? "that day is" : "those days are"} left out.`
  );
}

// --- overview metrics

/** The Active stations caption (spec 054). The count includes stations Mobi
 * has dropped from its list but riders used in the last 12 months. */
export function activeStationsCaption(active: number, listed: number): string {
  const rule = "Stations with trips in the last 12 months and a known location.";
  const off = active - listed;
  if (off <= 0) return `${rule} All are on Mobi's current list.`;
  // The count on Mobi's list is in the caption itself: the card's context
  // line has not been drawn since the cards lost their footers.
  const onList = `${listed} are on Mobi's current list.`;
  return off === 1
    ? `${rule} ${onList} 1 is not, and is shown where Mobi last listed it.`
    : `${rule} ${onList} ${off} are not, and are shown where Mobi last listed them.`;
}

export const overviewMetrics: OverviewMetric[] = [
  {
    id: "trips-analyzed",
    label: "Rider trips analyzed",
    value: meta.totals.trips.toLocaleString("en-CA"),
    caption:
      "Countable rider trips: excludes staff/rebalancing and error-flagged rides " +
      `(${meta.quality.rowsKept.toLocaleString("en-CA")} kept in the warehouse).`,
    context: `2017 – ${meta.sourceWindow.lastMonth}`,
  },
  {
    id: "distance-ridden",
    label: "Distance ridden",
    value: `${(meta.totals.distanceKm / 1e6).toFixed(1)}M km`,
    caption: "Total covered distance recorded across all rider trips.",
    context: `${meta.totals.years} years`,
  },
  {
    id: "active-stations",
    label: "Active stations",
    value: String(meta.totals.activeStations),
    caption: activeStationsCaption(meta.totals.activeStations, meta.totals.listedStations),
    context: `${meta.totals.listedStations} on Mobi's current list`,
  },
  {
    id: "ebike-share",
    label: "E-bike share",
    value:
      meta.totals.ebikeSharePctLatestYear !== null
        ? `${Math.round(meta.totals.ebikeSharePctLatestYear)}%`
        : "—",
    caption: "Share of trips on electric bikes in the current year to date.",
    context: meta.sourceWindow.lastMonth.slice(0, 4),
  },
];
