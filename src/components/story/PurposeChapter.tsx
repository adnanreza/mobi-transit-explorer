import { BarChart } from "@/components/charts/BarChart";
import type { Tone } from "@/components/charts/ChartFrame";
import { ChapterArticle } from "@/components/story/ChapterArticle";
import { purposeChapter } from "@/components/story/purposeContent";
import { stationsArtifact } from "@/data/stations";

// Every classified station, sorted by leisure share: the cliff between the
// seawall stations and the rest IS the chart.
const sorted = stationsArtifact.stations
  .filter((s) => s.leisureSharePct !== null)
  .sort((a, b) => (b.leisureSharePct ?? 0) - (a.leisureSharePct ?? 0));
const labels = sorted.map((s) => s.name);
const values = sorted.map((s) => s.leisureSharePct ?? 0);
const tones: Tone[] = sorted.map((s) => ((s.leisureSharePct ?? 0) >= 50 ? "blue" : "gray"));
const content = purposeChapter();
const percent = (value: number) => `${value}%`;

export default function PurposeChapter() {
  return (
    <ChapterArticle {...content}>
      <BarChart labels={labels} values={values} tones={tones} formatValue={percent} yMax={100} hideX />
    </ChapterArticle>
  );
}
