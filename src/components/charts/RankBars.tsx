import { useEffect, useRef, useState } from "react";
import { toneColor, type Tone } from "@/components/charts/ChartFrame";
import { ChartEmpty } from "@/components/charts/ChartEmpty";
import { valueY, yTicks } from "@/components/charts/scale";

type RankBarsProps = {
  rows: readonly { label: string; value: number; tone: Tone }[];
  /** Names the value in the tooltip ("Departures"). */
  valueLabel: string;
  formatValue?: (value: number) => string;
};

const plain = (value: number) => value.toLocaleString("en-CA");
// Axis labels in thousands ("10K"): four full numbers do not fit under the
// bars on a 320 px screen. The tooltip still gives the exact figure.
const compact = new Intl.NumberFormat("en-CA", { notation: "compact", maximumFractionDigits: 1 });

/** A short ranked list as horizontal bars: names down the left, a shared
 *  value axis along the bottom. Built from HTML boxes so the bars keep true
 *  rounded ends at any width. */
export function RankBars({ rows, valueLabel, formatValue = plain }: RankBarsProps) {
  const [hovered, setHovered] = useState<number | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);

  // A finger has no hover to end, so a tap elsewhere puts the tooltip away.
  useEffect(() => {
    if (hovered === null) return;
    const dismiss = (event: PointerEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) setHovered(null);
    };
    document.addEventListener("pointerdown", dismiss);
    return () => document.removeEventListener("pointerdown", dismiss);
  }, [hovered]);

  if (rows.length === 0) return <ChartEmpty />;

  // The longest bar nearly fills the track: this is a ranking, so the leader
  // sets the scale. Ticks are the round values that fit under it.
  const max = Math.max(0, ...rows.map((row) => row.value));
  const top = max > 0 ? max * 1.04 : 1;
  const ticks = yTicks(max, 4).filter((tick) => tick <= top);
  const share = (value: number) => 100 - valueY(value, top);

  return (
    <div
      ref={rootRef}
      className="grid h-full w-full min-w-0 font-mono text-[10px] leading-none text-[color:var(--chart-label)]"
      // The name column takes what its longest name needs, up to 42% of the
      // chart; longer names truncate rather than squeeze the bars.
      style={{ gridTemplateColumns: "fit-content(42%) minmax(0, 1fr)", gridTemplateRows: "minmax(0, 1fr) auto" }}
      onPointerLeave={(event) => {
        if (event.pointerType !== "touch") setHovered(null);
      }}
      onPointerCancel={() => setHovered(null)}
    >
      <ul className="flex min-w-0 flex-col overflow-hidden pr-2" aria-hidden="true">
        {rows.map((row) => (
          <li key={row.label} className="flex min-h-0 min-w-0 flex-1 items-center justify-end">
            {/* Two lines before cutting: on a phone, one line turns four
                Stanley Park stations into the same "Stanley Park - Sec…". */}
            <span className="line-clamp-2 text-right leading-[1.2]" title={row.label}>
              {row.label}
            </span>
          </li>
        ))}
      </ul>
      <div className="relative min-w-0">
        {ticks.map((tick) => (
          <span
            key={tick}
            aria-hidden="true"
            className="absolute inset-y-0 w-px bg-[color:var(--chart-grid)]"
            style={{ left: `${share(tick)}%` }}
          />
        ))}
        <ul className="relative flex h-full flex-col">
          {rows.map((row, i) => (
            <li
              key={row.label}
              className="flex min-h-0 flex-1 items-center"
              style={{ touchAction: "pan-y pinch-zoom" }}
              onPointerEnter={() => setHovered(i)}
              onPointerDown={() => setHovered(i)}
            >
              <span className="relative block h-[62%] max-h-7 w-full">
                <span
                  data-bar=""
                  className="block h-full rounded-[4px]"
                  style={{ width: `${share(row.value)}%`, background: toneColor[row.tone] }}
                />
                {hovered === i ? (
                  <span
                    role="status"
                    className="pointer-events-none absolute left-2 top-1/2 z-10 -translate-y-1/2 whitespace-nowrap rounded-md border px-2 py-1 text-[11px] leading-4 text-foreground"
                    style={{ background: "var(--chart-tip-bg)", borderColor: "var(--chart-tip-border)" }}
                  >
                    {valueLabel}: {formatValue(row.value)}
                  </span>
                ) : null}
              </span>
            </li>
          ))}
        </ul>
      </div>
      <span />
      <div className="relative mt-2 h-2.5" aria-hidden="true">
        {ticks.map((tick, i) => (
          <span
            key={tick}
            className={
              "absolute top-0 whitespace-nowrap " +
              // keep the first and a far-right label inside the chart
              (i === 0 ? "" : share(tick) > 88 ? "-translate-x-full" : "-translate-x-1/2")
            }
            style={{ left: `${share(tick)}%` }}
          >
            {compact.format(tick)}
          </span>
        ))}
      </div>
    </div>
  );
}
