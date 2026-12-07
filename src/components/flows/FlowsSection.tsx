import { useMemo, useState } from "react";
import { ChartBoundary } from "@/components/charts/ChartBoundary";
import { LineChart, type LineSeries } from "@/components/charts/LineChart";
import { StationFinder } from "@/components/StationFinder";
import { flows } from "@/data/flows";
import { stationsArtifact } from "@/data/stations";
import {
  eveningExporters,
  morningImporters,
  partYearNote,
  stationBalance,
  stationDayProfile,
  type DayType,
} from "@/components/flows/flowsContent";
import { cn } from "@/lib/utils";

const HOUR_LABELS = Array.from({ length: 24 }, (_, hour) => `${hour}:00`);
const DEFAULT_STATION = morningImporters(flows, 1)[0]?.id ?? "0021";

const oneDecimal = (value: number) => value.toLocaleString("en-CA", { maximumFractionDigits: 1 });

export function FlowsSection() {
  const [stationId, setStationId] = useState<string>(DEFAULT_STATION);
  const [dayType, setDayType] = useState<DayType>("weekday");

  const importers = morningImporters();
  const exporters = eveningExporters();
  const profile = useMemo(() => stationDayProfile(stationId, dayType), [stationId, dayType]);
  const balance = stationBalance(stationId);
  // Rebuilt only when the station or day type changes, so the chart keeps
  // its geometry while the pointer moves over it.
  const profileSeries = useMemo<LineSeries[]>(
    () => [
      { label: "Departures (draining)", values: profile?.dep ?? [], tone: "grayStrong", fill: true },
      { label: "Returns (filling)", values: profile?.ret ?? [], tone: "blue", fill: true },
    ],
    [profile],
  );
  const stationName =
    stationsArtifact.stations.find((s) => s.id === stationId)?.name ?? stationId;
  const partYear = partYearNote(stationId);

  return (
    <div className="space-y-16">
      <div>
        <p className="max-w-3xl text-3xl font-medium leading-tight tracking-[-0.02em] text-foreground sm:text-5xl">
          An estimated {flows.networkDailyRebalancing.toLocaleString("en-CA")} bikes a day,
          moved by hand.
        </p>
        <p className="mt-6 max-w-2xl text-base leading-7 text-muted-foreground">
          Riders don't return bikes where they found them. Offices soak up
          bikes every weekday morning; homes and beaches drain them back out
          by night. The imbalance riders create is work Mobi's crews must
          undo. The number above is the average daily redistribution the trip
          data implies. Mobi removes its own crew trips before publishing, so
          this is inference, and it's labelled that way in the methodology.
        </p>
      </div>

      <div className="grid min-w-0 gap-x-12 gap-y-10 border-t border-border pt-10 md:grid-cols-2 [&>*]:min-w-0">
        <RankedList
          title="Filling up on weekday mornings"
          caption="Net bikes gained, 7:00–11:00, per weekday: the commute's landing zones."
          rows={importers}
          unit="gained/morning"
        />
        <RankedList
          title="Draining on weekday evenings"
          caption="Net bikes shed, 16:00–20:00, per weekday: where the ride home starts."
          rows={exporters}
          unit="shed/evening"
        />
      </div>

      <div className="border-t border-border pt-10">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <div className="max-w-xs flex-1">
            <StationFinder
              selectedStationId={stationId}
              onStationSelect={setStationId}
            />
          </div>
          <div className="flex gap-1" role="group" aria-label="Day type">
            {(["weekday", "weekend"] as const).map((option) => (
              <button
                key={option}
                type="button"
                aria-pressed={dayType === option}
                onClick={() => setDayType(option)}
                className={cn(
                  "px-3 py-1.5 text-sm transition-colors",
                  dayType === option
                    ? "text-foreground underline decoration-1 underline-offset-8"
                    : "text-muted-foreground hover:text-foreground",
                )}
              >
                {option === "weekday" ? "Weekdays" : "Weekends"}
              </button>
            ))}
          </div>
        </div>

        <p className="mt-6 text-base font-medium tracking-tight text-foreground">
          {stationName}
          <span className="font-normal text-muted-foreground">
            {": "}
            a typical {dayType === "weekday" ? "weekday" : "weekend day"}, hour by hour
          </span>
        </p>
        <div
          className="mt-4 h-64 min-w-0 sm:h-72"
          role="img"
          aria-label={`${stationName}: average departures and returns per hour on a typical ${dayType === "weekday" ? "weekday" : "weekend day"}`}
        >
          <ChartBoundary>
            <LineChart
              labels={HOUR_LABELS}
              series={profileSeries}
              formatValue={oneDecimal}
              yTitle="bikes per hour (avg)"
              maxXTicks={8}
              legend
            />
          </ChartBoundary>
        </div>
        {balance ? (
          <p className="mt-4 max-w-2xl text-sm leading-6 text-muted-foreground">
            Average arrivals and departures per {dayType === "weekday" ? "weekday" : "weekend day"},
            by hour. Over the trailing year this station's intraday imbalance
            peaks at about {balance.avgPeakSwing.toLocaleString("en-CA")} bikes
            on a typical day
            {Math.abs(balance.avgDailyNet) >= 0.5
              ? `, and it ends the day ${Math.abs(balance.avgDailyNet).toLocaleString("en-CA")} bikes ${
                  balance.avgDailyNet > 0 ? "over" : "short"
                } on average`
              : ""}
            .
          </p>
        ) : null}
        {partYear ? (
          <p className="mt-2 max-w-2xl text-sm leading-6 text-muted-foreground">{partYear}</p>
        ) : null}
      </div>
    </div>
  );
}

function RankedList({
  title,
  caption,
  rows,
  unit,
}: {
  title: string;
  caption: string;
  rows: { id: string; name: string; bikesPerDay: number }[];
  unit: string;
}) {
  const max = Math.max(...rows.map((row) => row.bikesPerDay), 1);
  return (
    <div>
      <h3 className="eyebrow">{title}</h3>
      <p className="mt-2 text-sm text-muted-foreground">{caption}</p>
      <ol className="mt-4 space-y-3">
        {rows.map((row) => (
          <li key={row.id} className="flex items-center gap-3">
            <span className="min-w-0 flex-1 truncate text-sm font-medium text-foreground sm:max-w-56 sm:flex-none">
              {row.name}
            </span>
            <span
              className="hidden h-1.5 rounded-full bg-primary/70 sm:block"
              style={{ width: `${(row.bikesPerDay / max) * 100}%`, maxWidth: "30%" }}
              aria-hidden="true"
            />
            <span className="shrink-0 text-sm text-muted-foreground tabular-nums">
              {row.bikesPerDay} {unit}
            </span>
          </li>
        ))}
      </ol>
    </div>
  );
}
