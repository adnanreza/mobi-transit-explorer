import { lazy, type ReactNode } from "react";
import { ChartBoundary } from "@/components/charts/ChartBoundary";
import { LineChart, type LineSeries } from "@/components/charts/LineChart";
import { Deferred } from "@/components/Deferred";
import { Ghost } from "@/components/Skeletons";
import { hourly, lastCompleteYear } from "@/data";

// The busiest-stations chart reads the per-station artifact, which loads
// after first paint. Its outline holds the same box until it arrives.
const BusiestStations = lazy(() => import("@/components/BusiestStations"));

const latestHourly = hourly.find((row) => row.year === lastCompleteYear);
const hourLabels = Array.from({ length: 24 }, (_, hour) => `${hour}:00`);

// Compare like with like: a year has ~2.5x more weekdays than weekend days,
// so the chart shows average departures per day of each type, not totals.
function dayTypeCounts(year: number): { weekdays: number; weekendDays: number } {
  let weekdays = 0;
  let weekendDays = 0;
  const date = new Date(Date.UTC(year, 0, 1));
  while (date.getUTCFullYear() === year) {
    const day = date.getUTCDay();
    if (day === 0 || day === 6) weekendDays += 1;
    else weekdays += 1;
    date.setUTCDate(date.getUTCDate() + 1);
  }
  return { weekdays, weekendDays };
}

const { weekdays, weekendDays } = dayTypeCounts(lastCompleteYear);
const hourlySeries: LineSeries[] = [
  {
    label: "Weekday",
    values: (latestHourly?.weekday ?? []).map((v) => Math.round(v / weekdays)),
    tone: "grayStrong",
    fill: true,
  },
  {
    label: "Weekend day",
    values: (latestHourly?.weekend ?? []).map((v) => Math.round(v / weekendDays)),
    tone: "blue",
    fill: true,
  },
];

export function RealMobiCharts() {
  return (
    <div className="grid gap-x-12 gap-y-16 lg:grid-cols-2">
      <ChartBlock
        title={`Departures per day by hour, ${lastCompleteYear}`}
        caption="Average departures on a weekday vs a weekend day. Weekdays peak twice, at the morning and evening commutes. Weekends build to one long afternoon. Timestamps are hour-rounded at source."
      >
        <LineChart
          labels={latestHourly ? hourLabels : []}
          series={hourlySeries}
          yTitle="departures per day (avg)"
          maxXTicks={8}
          legend
        />
      </ChartBlock>

      <Deferred
        what="the busiest-stations chart"
        fallback={
          <div aria-hidden="true">
            <Ghost className="h-3 w-48" />
            <Ghost className="mt-4 h-64 w-full" />
            <Ghost className="mt-4 h-4 w-5/6 max-w-xl" />
          </div>
        }
      >
        <BusiestStations />
      </Deferred>
    </div>
  );
}

export function ChartBlock({
  title,
  caption,
  children,
}: {
  title: string;
  caption: string;
  children: ReactNode;
}) {
  return (
    <figure className="min-w-0">
      <h3 className="eyebrow">{title}</h3>
      <div className="mt-4 h-64 min-w-0" role="img" aria-label={caption}>
        <ChartBoundary>{children}</ChartBoundary>
      </div>
      <figcaption className="mt-4 max-w-xl text-sm leading-6 text-muted-foreground">
        {caption}
      </figcaption>
    </figure>
  );
}
