import { useState } from "react";
import { forecast, monthRangeLabel, trainedThroughYear } from "@/data";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

const RAIN_LABELS: Record<number, string> = {
  0: "Dry",
  2: "Light rain (2 mm)",
  10: "Rainy (10 mm)",
  25: "Pouring (25 mm)",
};

const fmt = (value: number) => value.toLocaleString("en-CA");

// The average signed error, which a typical-miss figure hides.
// "It runs high: its predictions average 271 trips a day above the actual count."
function signedErrorSentence(bias: number): string {
  if (bias === 0) return "It runs neither high nor low on average.";
  const high = bias > 0;
  return `It runs ${high ? "high" : "low"}: its predictions average ${fmt(Math.abs(bias))} trips a day ${high ? "above" : "below"} the actual count.`;
}

// "runs 180 a day high"
function runsPhrase(bias: number): string {
  if (bias === 0) return "runs neither high nor low";
  return `runs ${fmt(Math.abs(bias))} a day ${bias > 0 ? "high" : "low"}`;
}

// "2025 was predicted by a model trained on 2,758 days through 2024 and 2026
// by one trained on 3,109 days through 2025"
function yearlyModelsPhrase(): string {
  const parts = forecast.modelCard.evaluation.years.map(
    (row, i) =>
      `${row.year} ${i === 0 ? "was predicted by a model" : "by one"} trained on ${fmt(row.nTrain)} days through ${trainedThroughYear(row.trainRange)}`,
  );
  if (parts.length < 2) return parts.join("");
  return `${parts.slice(0, -1).join(", ")}${parts.length > 2 ? "," : ""} and ${parts[parts.length - 1]}`;
}

// A lookup into the precomputed prediction grid — no ML runs in the browser.
export function WeatherModelBlock() {
  const [month, setMonth] = useState(6); // July
  const [dayType, setDayType] = useState<0 | 1>(1); // weekend
  const [tempIdx, setTempIdx] = useState(
    forecast.tempBandsC.indexOf(22) === -1 ? 5 : forecast.tempBandsC.indexOf(22),
  );
  const [rainIdx, setRainIdx] = useState(0);

  const trips = forecast.grid[month][dayType][tempIdx][rainIdx];
  const card = forecast.modelCard;
  const { holdout, last12Months: last12 } = card.evaluation;

  // Flag month/temperature combinations Vancouver has never recorded (e.g. a
  // 22°C January) rather than showing a confident extrapolated number.
  const selectedTempC = forecast.tempBandsC[tempIdx];
  const monthRange = forecast.monthMeanTempRangeC[String(month + 1)];
  const outOfRange =
    monthRange !== undefined &&
    (selectedTempC < Math.floor(monthRange[0]) || selectedTempC > Math.ceil(monthRange[1]));
  const monthName = MONTHS[month];

  return (
    <div>
      <div className="grid gap-3 border-t border-border pt-10 sm:grid-cols-4">
        <Picker
          label="Month"
          value={String(month)}
          onChange={(v) => setMonth(Number(v))}
          options={MONTHS.map((m, i) => ({ value: String(i), label: m }))}
        />
        <Picker
          label="Day type"
          value={String(dayType)}
          onChange={(v) => setDayType(Number(v) as 0 | 1)}
          options={[
            { value: "0", label: "Weekday" },
            { value: "1", label: "Weekend day" },
          ]}
        />
        <Picker
          label="Temperature"
          value={String(tempIdx)}
          onChange={(v) => setTempIdx(Number(v))}
          options={forecast.tempBandsC.map((t, i) => ({
            value: String(i),
            label: `${t}°C`,
          }))}
        />
        <Picker
          label="Rain"
          value={String(rainIdx)}
          onChange={(v) => setRainIdx(Number(v))}
          options={forecast.rainLevelsMm.map((r, i) => ({
            value: String(i),
            label: RAIN_LABELS[r] ?? `${r} mm`,
          }))}
        />
      </div>

      {outOfRange ? (
        <p className="mt-8 max-w-xl text-2xl font-medium leading-snug tracking-tight text-foreground sm:text-3xl">
          No {monthName} on record has averaged {selectedTempC}°C
          <span className="text-muted-foreground">. That's outside the observed range, so the model won't guess.</span>
        </p>
      ) : (
        <>
          <p className="mt-8 text-4xl font-medium tracking-[-0.02em] text-foreground tabular-nums sm:text-5xl">
            ≈ {trips.toLocaleString("en-CA")}{" "}
            <span className="text-xl font-normal text-muted-foreground sm:text-2xl">
              trips on a day like this
            </span>
          </p>
          <p className="mt-2 text-sm text-muted-foreground">
            at {card.gridReferenceYear} ridership levels
          </p>
        </>
      )}

      <p className="mt-6 max-w-2xl text-xs leading-5 text-muted-foreground">
        Model card: {card.features.length} inputs, and more rain can never
        predict more trips. The forecast is graded one year at a time. Each
        year is predicted, given each day's recorded temperature and rain, by
        a model trained only on the years before it, so no day is scored by a
        model that saw it: {yearlyModelsPhrase()}. A year joins training once
        the data reaches the January after it. Over all {fmt(holdout.n)}{" "}
        scored days ({monthRangeLabel(holdout.range)}), it misses by{" "}
        {fmt(holdout.model.mae)} trips a day on average.{" "}
        {signedErrorSentence(holdout.model.bias)} R² is {holdout.model.r2}:
        the share of all variation in daily trips across those days that it
        accounts for, most of which is the difference between seasons (1
        would be perfect). Two simple yardsticks on the same days, which use
        the calendar alone: the average for the same month and day type
        (weekday or weekend) over the training years misses by{" "}
        {fmt(holdout.yardsticks.multiYearAverage.mae)}, and the same month and
        day type the year before by{" "}
        {fmt(holdout.yardsticks.sameMonthLastYear.mae)}. Over the last 12
        months ({monthRangeLabel(last12.range)}, {fmt(last12.n)} scored
        days), it misses by {fmt(last12.model.mae)} a day on average and{" "}
        {runsPhrase(last12.model.bias)}; the yardsticks miss by{" "}
        {fmt(last12.yardsticks.multiYearAverage.mae)} (the average) and{" "}
        {fmt(last12.yardsticks.sameMonthLastYear.mae)} (the year before).
      </p>
      <p className="mt-3 max-w-2xl text-xs leading-5 text-muted-foreground">
        The predictions above come from a separate model, refit on all data
        through {card.gridFitRange.split(" to ").pop()} and set to{" "}
        {card.gridReferenceYear} levels. It is not the one graded above.
        Weather from {card.station}. Predictions are only meaningful within
        each month's historically observed temperature range, and never fall
        below the fewest trips ever seen in a day. Associations, not causal
        claims: the data has no events, and holidays are a single flag.
      </p>
    </div>
  );
}

function Picker({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: { value: string; label: string }[];
}) {
  return (
    <label className="block">
      <span className="eyebrow">{label}</span>
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger aria-label={label} className="mt-2 w-full">
          <SelectValue />
        </SelectTrigger>
        <SelectContent className="max-h-72">
          {options.map((option) => (
            <SelectItem key={option.value} value={option.value}>
              {option.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </label>
  );
}
