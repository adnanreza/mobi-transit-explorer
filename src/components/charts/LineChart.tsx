import { memo, useMemo } from "react";
import {
  ChartFrame,
  ChartTooltip,
  GridLines,
  HoverSurface,
  PlotSvg,
  toneColor,
  toneWash,
  useHoverIndex,
  type AxisTick,
  type Tone,
} from "@/components/charts/ChartFrame";
import { ChartEmpty } from "@/components/charts/ChartEmpty";
import { areaPath, linePath, type Point } from "@/components/charts/paths";
import { pointX, tickIndexes, valueY, yTicks } from "@/components/charts/scale";

export type LineSeries = {
  /** Named in the legend and tooltip. An unnamed series shows its value alone. */
  label?: string;
  /** One value per x label; null leaves a gap in the line. */
  values: readonly (number | null)[];
  tone: Tone;
  width?: number;
  /** Wash the area under the line. */
  fill?: boolean;
  /** Keep this series out of the tooltip and legend (an overlay that repeats
   *  another series' values). */
  quiet?: boolean;
};

type LineChartProps = {
  labels: readonly string[];
  series: readonly LineSeries[];
  /** Formats axis ticks and tooltip values. */
  formatValue?: (value: number) => string;
  yTitle?: string;
  /** Fix the top of the axis; otherwise it is the first round value above the data. */
  yMax?: number;
  maxXTicks?: number;
  /** Label exactly these points on the x axis, in place of an even stride
   *  (every January of a monthly series, say). */
  xTicks?: readonly number[];
  /** Shortens an x label on the axis; the tooltip keeps the full label. */
  tickLabel?: (label: string) => string;
  legend?: boolean;
};

const plain = (value: number) => value.toLocaleString("en-CA");

type Drawn = { key: number; line: string; area: string | null; tone: Tone; width: number };

// The drawn lines never change while the pointer moves, so they sit behind
// memo and only the hover layer re-renders.
const Plot = memo(function Plot({ ticks, drawn }: { ticks: AxisTick[]; drawn: Drawn[] }) {
  return (
    <PlotSvg>
      <GridLines ticks={ticks} />
      {drawn.map((s) =>
        s.area ? <path key={`a${s.key}`} d={s.area} fill={toneWash[s.tone]} stroke="none" /> : null,
      )}
      {drawn.map((s) => (
        <path
          key={`l${s.key}`}
          d={s.line}
          fill="none"
          stroke={toneColor[s.tone]}
          strokeWidth={s.width}
          strokeLinejoin="round"
          strokeLinecap="round"
          vectorEffect="non-scaling-stroke"
        />
      ))}
    </PlotSvg>
  );
});

export function LineChart({
  labels,
  series,
  formatValue = plain,
  yTitle,
  yMax,
  maxXTicks = 10,
  xTicks,
  tickLabel,
  legend = false,
}: LineChartProps) {
  const count = labels.length;
  const geometry = useMemo(() => {
    const dataMax = Math.max(0, ...series.flatMap((s) => s.values.filter((v): v is number => v !== null)));
    const ticks = yTicks(yMax ?? dataMax);
    const top = yMax ?? ticks[ticks.length - 1];
    const points = series.map((s) =>
      labels.map((_, i): Point | null => {
        const value = s.values[i];
        return value === null || value === undefined ? null : [pointX(i, count), valueY(value, top)];
      }),
    );
    return {
      points,
      yAxis: ticks.filter((t) => t <= top).map((t) => ({ at: valueY(t, top), label: formatValue(t) })),
      xAxis: (xTicks ?? tickIndexes(count, maxXTicks))
        .filter((i) => i >= 0 && i < count)
        .map((i) => ({ at: pointX(i, count), label: tickLabel ? tickLabel(labels[i]) : labels[i] })),
      drawn: series.map(
        (s, i): Drawn => ({
          key: i,
          line: linePath(points[i]),
          area: s.fill ? areaPath(points[i]) : null,
          tone: s.tone,
          width: s.width ?? 1.5,
        }),
      ),
    };
  }, [labels, series, count, yMax, maxXTicks, xTicks, tickLabel, formatValue]);

  const { index, plotRef, handlers } = useHoverIndex(count, "point");

  const hasData = count > 0 && geometry.points.some((run) => run.some((p) => p !== null));
  if (!hasData) return <ChartEmpty />;

  const named = series.filter((s) => !s.quiet && s.label);
  const at = index === null ? 0 : pointX(index, count);

  return (
    <ChartFrame
      yTicks={geometry.yAxis}
      xTicks={geometry.xAxis}
      xAnchor="spread"
      yTitle={yTitle}
      legend={legend ? named.map((s) => ({ label: s.label ?? "", tone: s.tone })) : undefined}
    >
      <Plot ticks={geometry.yAxis} drawn={geometry.drawn} />
      <HoverSurface plotRef={plotRef} handlers={handlers}>
        {index !== null ? (
          <>
            <span
              aria-hidden="true"
              className="absolute inset-y-0 w-px -translate-x-1/2 bg-[color:var(--chart-gray-strong)] opacity-60"
              style={{ left: `${at}%` }}
            />
            {series.map((s, i) => {
              const point = geometry.points[i][index];
              return point && !s.quiet ? (
                <span
                  key={i}
                  aria-hidden="true"
                  className="absolute h-[7px] w-[7px] -translate-x-1/2 -translate-y-1/2 rounded-full border border-background"
                  style={{ left: `${point[0]}%`, top: `${point[1]}%`, background: toneColor[s.tone] }}
                />
              ) : null;
            })}
            <ChartTooltip
              at={at}
              title={labels[index]}
              rows={series.flatMap((s) => {
                const value = s.values[index];
                return s.quiet || value === null || value === undefined
                  ? []
                  : [{ label: s.label, value: formatValue(value), tone: series.length > 1 ? s.tone : undefined }];
              })}
            />
          </>
        ) : null}
      </HoverSurface>
    </ChartFrame>
  );
}
