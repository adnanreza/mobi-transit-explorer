import { lazy, type ReactNode } from "react";
import { BarChart } from "@/components/charts/BarChart";
import { LineChart, type LineSeries } from "@/components/charts/LineChart";
import type { Tone } from "@/components/charts/ChartFrame";
import { Deferred } from "@/components/Deferred";
import { ChapterArticle, ChapterGhost } from "@/components/story/ChapterArticle";
import { airquality, lastCompleteYear, monthly, seasonality, weather, yearly } from "@/data";
import {
  chapterIds,
  ebikeChapter,
  growthChapter,
  membershipChapter,
  pandemicChapter,
  seasonsChapter,
  smokeChapter,
  weatherChapter,
  type Chapter,
  type ChapterId,
} from "@/components/story/storyContent";

// The purpose chapter charts every station, so it needs the per-station
// artifact. That file loads after first paint; the chapter follows it in.
const PurposeChapter = lazy(() => import("@/components/story/PurposeChapter"));

const MONTH_LABELS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

const percent = (value: number) => `${value}%`;

// Chart inputs are built once at module load: they depend only on the
// generated data, and stable references let each chart keep its geometry
// between renders.

// A monthly axis is labelled once a year, at January, with the year alone.
// "2017-01 2018-01 2019-01" ran into itself on a phone, and an even stride
// drifts off January as soon as the record is not a whole number of years.
const yearOf = (month: string) => month.slice(0, 4);
function januaries(months: readonly string[], max = 10): number[] | undefined {
  const starts = months.flatMap((month, i) => (month.endsWith("-01") ? [i] : []));
  if (starts.length === 0) return undefined;
  const stride = Math.ceil(starts.length / max);
  return starts.filter((_, i) => i % stride === 0);
}

const monthLabels = monthly.map((m) => m.month);
const monthTicks = januaries(monthLabels);
const monthlyTrips = monthly.map((m) => m.trips);

const growthSeries: LineSeries[] = [{ values: monthlyTrips, tone: "blue", fill: true }];

const completeSeasons = seasonality.filter(
  (r) => r.year <= lastCompleteYear && r.tripsByMonth.every((m) => m !== null && m > 0),
);
const seasonsSeries: LineSeries[] = completeSeasons.map((r) => ({
  label: String(r.year),
  values: r.tripsByMonth,
  tone: r.year === lastCompleteYear ? "blue" : "gray",
  width: r.year === lastCompleteYear ? 2 : 1,
}));

// The grey line is the whole record; the blue stretch repeats June 2019 to
// June 2022 on top of it, so it stays out of the tooltip.
const inPandemicWindow = (month: string) => month >= "2019-06" && month <= "2022-06";
const pandemicSeries: LineSeries[] = [
  { values: monthlyTrips, tone: "gray", width: 1 },
  { values: monthly.map((m) => (inPandemicWindow(m.month) ? m.trips : null)), tone: "blue", width: 2, quiet: true },
];

const ebikeMonths = monthly.filter((m) => m.ebikeTrips !== null && m.ebikeTrips > 0);
const ebikeLabels = ebikeMonths.map((m) => m.month);
const ebikeTicks = januaries(ebikeLabels);
const ebikeSeries: LineSeries[] = [
  {
    values: ebikeMonths.map((m) => Math.round((1000 * (m.ebikeTrips ?? 0)) / m.trips) / 10),
    tone: "blue",
    fill: true,
  },
];

// True per-day averages, one bar per Environment Canada temperature band.
const weatherLabels = weather.map((w) => `${w.tempBandC}°`);
const weatherValues = weather.map((w) => w.tripsPerDay);
const peakBand = weatherValues.indexOf(Math.max(...weatherValues));
const weatherTones: Tone[] = weather.map((_, i) => (i === peakBand ? "blue" : "gray"));

// The September 2020 smoke event, one bar per day. Smoke days carry the
// accent; clear days stay grey; the caption decodes both.
const smokeDays = airquality.sept2020;
const smokeLabels = smokeDays.map((d) => `${MONTH_LABELS[Number(d.date.slice(5, 7)) - 1]} ${Number(d.date.slice(8, 10))}`);
const smokeValues = smokeDays.map((d) => d.trips);
const smokeTones: Tone[] = smokeDays.map((d) => (d.smoke ? "blue" : "gray"));

// Share of each pass type over the years: Corporate highlighted, the rest in
// the grey ramp. Five lines need naming, so this chart has a legend.
const membershipGroups: { key: string; tone: Tone; width: number }[] = [
  { key: "Corporate", tone: "blue", width: 2 },
  { key: "365 Annual", tone: "ink", width: 1.5 },
  { key: "Casual", tone: "grayStrong", width: 1.5 },
  { key: "Monthly", tone: "gray", width: 1.5 },
  { key: "Community", tone: "faint", width: 1.5 },
];
const membershipYears = yearly.filter((y) => y.year <= lastCompleteYear);
const membershipLabels = membershipYears.map((y) => String(y.year));
const membershipSeries: LineSeries[] = membershipGroups.map((group) => ({
  label: group.key,
  values: membershipYears.map((row) => {
    const total = Object.values(row.membershipMix).reduce((a, b) => a + b, 0) || 1;
    return Math.round((1000 * (row.membershipMix[group.key] ?? 0)) / total) / 10;
  }),
  tone: group.tone,
  width: group.width,
}));

type LightChapterId = Exclude<ChapterId, "purpose">;

const content: Record<LightChapterId, Chapter> = {
  growth: growthChapter(),
  seasons: seasonsChapter(),
  pandemic: pandemicChapter(),
  ebikes: ebikeChapter(),
  weather: weatherChapter(),
  smoke: smokeChapter(),
  membership: membershipChapter(),
};

const charts: Record<LightChapterId, ReactNode> = {
  growth: <LineChart labels={monthLabels} series={growthSeries} xTicks={monthTicks} tickLabel={yearOf} />,
  seasons: <LineChart labels={MONTH_LABELS} series={seasonsSeries} maxXTicks={12} />,
  pandemic: <LineChart labels={monthLabels} series={pandemicSeries} xTicks={monthTicks} tickLabel={yearOf} />,
  ebikes: (
    <LineChart labels={ebikeLabels} series={ebikeSeries} formatValue={percent} xTicks={ebikeTicks} tickLabel={yearOf} />
  ),
  weather: (
    <BarChart labels={weatherLabels} values={weatherValues} tones={weatherTones} yTitle="trips per day" maxXTicks={20} />
  ),
  // The chapter copy handles an empty window; an empty chart says so in
  // words (ChartEmpty) instead of drawing a bare axis.
  smoke: <BarChart labels={smokeLabels} values={smokeValues} tones={smokeTones} maxXTicks={7} />,
  membership: <LineChart labels={membershipLabels} series={membershipSeries} formatValue={percent} legend />,
};

export function StorySection() {
  return (
    <div className="space-y-28 sm:space-y-36">
      {chapterIds.map((id) =>
        id === "purpose" ? (
          <Deferred key={id} fallback={<ChapterGhost id={id} />} what="this chapter" anchorId={`story-${id}`}>
            <PurposeChapter />
          </Deferred>
        ) : (
          <ChapterArticle key={id} {...content[id]}>
            {charts[id]}
          </ChapterArticle>
        ),
      )}
    </div>
  );
}
