import { areaPath, linePath, type Point } from "@/components/charts/paths";
import { pointX, valueY } from "@/components/charts/scale";

type MiniTrendChartProps = {
  data: number[];
  ariaLabel: string;
};

/** A word-sized trend line: no axes, no tooltip, just the shape. */
export function MiniTrendChart({ data, ariaLabel }: MiniTrendChartProps) {
  const top = Math.max(1, ...data);
  // Keep the stroke clear of the box edges: 8% headroom above the peak.
  const points: Point[] = data.map((value, i) => [pointX(i, data.length), valueY(value, top * 1.08)]);
  return (
    <svg
      role="img"
      aria-label={ariaLabel}
      className="h-7 w-24 overflow-visible"
      viewBox="0 0 100 100"
      preserveAspectRatio="none"
    >
      <path d={areaPath(points)} fill="var(--chart-blue-soft)" stroke="none" />
      <path
        d={linePath(points)}
        fill="none"
        stroke="var(--chart-blue)"
        strokeWidth={2}
        strokeLinejoin="round"
        strokeLinecap="round"
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  );
}
