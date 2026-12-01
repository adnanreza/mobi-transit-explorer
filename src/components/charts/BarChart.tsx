import { memo, useMemo } from "react";
import {
  ChartFrame,
  ChartTooltip,
  GridLines,
  HoverSurface,
  PlotSvg,
  toneColor,
  useHoverIndex,
  type AxisTick,
  type Tone,
} from "@/components/charts/ChartFrame";
import { ChartEmpty } from "@/components/charts/ChartEmpty";
import { bandCentre, tickIndexes, valueY, yTicks } from "@/components/charts/scale";

type BarChartProps = {
  labels: readonly string[];
  values: readonly number[];
  /** One tone per bar. */
  tones: readonly Tone[];
  formatValue?: (value: number) => string;
  yTitle?: string;
  yMax?: number;
  maxXTicks?: number;
  /** Drop the x labels (a chart of hundreds of unnamed bars). */
  hideX?: boolean;
};

const plain = (value: number) => value.toLocaleString("en-CA");

type Bar = { x: number; y: number; width: number; height: number; tone: Tone };

const Plot = memo(function Plot({ ticks, bars, dense }: { ticks: AxisTick[]; bars: Bar[]; dense: boolean }) {
  return (
    <PlotSvg>
      <GridLines ticks={ticks} />
      {/* A few wide bars want hard pixel edges. Hundreds of hairline bars
          want antialiasing, or neighbours round to uneven widths. */}
      <g shapeRendering={dense ? "auto" : "crispEdges"}>
        {bars.map((bar, i) => (
          <rect key={i} x={bar.x} y={bar.y} width={bar.width} height={bar.height} fill={toneColor[bar.tone]} />
        ))}
      </g>
    </PlotSvg>
  );
});

export function BarChart({
  labels,
  values,
  tones,
  formatValue = plain,
  yTitle,
  yMax,
  maxXTicks = 12,
  hideX = false,
}: BarChartProps) {
  const count = values.length;
  const dense = count > 60;
  const geometry = useMemo(() => {
    const ticks = yTicks(yMax ?? Math.max(0, ...values));
    const top = yMax ?? ticks[ticks.length - 1];
    const band = count > 0 ? 100 / count : 100;
    // Dense charts read as one silhouette, so their bars touch.
    const gap = dense ? 0 : count > 20 ? 0.15 : 0.28;
    return {
      yAxis: ticks.filter((t) => t <= top).map((t) => ({ at: valueY(t, top), label: formatValue(t) })),
      xAxis: hideX
        ? []
        : tickIndexes(count, maxXTicks).map((i) => ({ at: bandCentre(i, count), label: labels[i] })),
      bars: values.map((value, i): Bar => {
        const y = valueY(Math.max(0, value), top);
        return {
          x: (i + gap / 2) * band,
          y,
          width: (1 - gap) * band,
          height: 100 - y,
          tone: tones[i] ?? "gray",
        };
      }),
    };
  }, [labels, values, tones, count, dense, yMax, maxXTicks, hideX, formatValue]);

  const { index, plotRef, handlers } = useHoverIndex(count, "band");

  if (count === 0) return <ChartEmpty />;

  return (
    <ChartFrame yTicks={geometry.yAxis} xTicks={geometry.xAxis} yTitle={yTitle}>
      <Plot ticks={geometry.yAxis} bars={geometry.bars} dense={dense} />
      <HoverSurface plotRef={plotRef} handlers={handlers}>
        {index !== null ? (
          <>
            <span
              aria-hidden="true"
              className="absolute inset-y-0 bg-foreground opacity-[0.06]"
              style={{ left: `${(index / count) * 100}%`, width: `max(${100 / count}%, 1px)` }}
            />
            <ChartTooltip
              at={bandCentre(index, count)}
              title={labels[index]}
              rows={[{ value: formatValue(values[index]) }]}
            />
          </>
        ) : null}
      </HoverSurface>
    </ChartFrame>
  );
}
