import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from "react";
import { cn } from "@/lib/utils";

// The shared furniture of every chart: axes, legend, tooltip and hover
// tracking. Charts are plain SVG and HTML placed in percent of the plot box.
// Nothing is measured and nothing is drawn onto a canvas, so a chart is on the
// page the moment its markup is, cannot lose its pixels, and follows the theme
// through CSS variables alone (--chart-* in index.css).

export type Tone = "blue" | "ink" | "gray" | "grayStrong" | "faint";

export const toneColor: Record<Tone, string> = {
  blue: "var(--chart-blue)",
  ink: "var(--chart-ink)",
  gray: "var(--chart-gray)",
  grayStrong: "var(--chart-gray-strong)",
  faint: "var(--chart-faint)",
};

/** The wash drawn under a filled line of each tone. */
export const toneWash: Record<Tone, string> = {
  blue: "var(--chart-blue-soft)",
  ink: "var(--chart-gray-soft)",
  gray: "var(--chart-gray-soft)",
  grayStrong: "var(--chart-gray-soft)",
  faint: "var(--chart-gray-soft)",
};

export type AxisTick = { at: number; label: string };

type ChartFrameProps = {
  yTicks: AxisTick[];
  xTicks?: AxisTick[];
  /** How an x label sits on its tick. A line chart's points run edge to edge,
   *  so its labels slide from left-aligned at the first point to right-aligned
   *  at the last ("spread"); that keeps every gap equal and nothing hangs off
   *  the plot. A bar chart's labels sit centred under their bars. */
  xAnchor?: "spread" | "centre";
  yTitle?: string;
  legend?: { label: string; tone: Tone }[];
  /** The plot: an SVG that fills the box, plus any overlays. */
  children: ReactNode;
  className?: string;
};

export function ChartFrame({ yTicks, xTicks, xAnchor = "centre", yTitle, legend, children, className }: ChartFrameProps) {
  // The widest label, set invisibly, gives the axis column its width; the
  // real labels are then pinned to their tick heights.
  const widest = yTicks.reduce((a, b) => (b.label.length > a.length ? b.label : a), "");
  return (
    <div
      className={cn(
        "grid h-full w-full min-w-0 pt-1.5 font-mono text-[10px] leading-none text-[color:var(--chart-label)]",
        className,
      )}
      style={{
        gridTemplateColumns: "auto auto minmax(0, 1fr)",
        gridTemplateRows: "minmax(0, 1fr) auto auto",
      }}
    >
      {yTitle ? (
        <div className="flex items-center pr-1.5" style={{ gridColumn: 1, gridRow: 1 }}>
          <span className="whitespace-nowrap" style={{ writingMode: "vertical-rl", transform: "rotate(180deg)" }}>
            {yTitle}
          </span>
        </div>
      ) : null}
      <div className="relative mr-2" style={{ gridColumn: 2, gridRow: 1 }}>
        <span className="invisible block whitespace-nowrap">{widest}</span>
        {yTicks.map((tick) => (
          <span
            key={tick.at}
            className="absolute right-0 -translate-y-1/2 whitespace-nowrap"
            style={{ top: `${tick.at}%` }}
          >
            {tick.label}
          </span>
        ))}
      </div>
      <div className="relative min-w-0" style={{ gridColumn: 3, gridRow: 1 }}>
        {children}
      </div>
      {xTicks && xTicks.length > 0 ? (
        <div className="relative mt-2 h-2.5" style={{ gridColumn: 3, gridRow: 2 }}>
          {xTicks.map((tick, i) => (
            <span
              key={`${tick.at}-${tick.label}`}
              className={cn(
                "absolute top-0 whitespace-nowrap",
                xAnchor === "centre" &&
                  (tick.at < 4 ? "" : tick.at >= 96 ? "-translate-x-full" : "-translate-x-1/2"),
                // Phones get every other label: the same ticks at half the width.
                i % 2 === 1 && "hidden sm:inline",
              )}
              style={
                xAnchor === "spread"
                  ? { left: `${tick.at}%`, transform: `translateX(-${tick.at}%)` }
                  : { left: `${tick.at}%` }
              }
            >
              {tick.label}
            </span>
          ))}
        </div>
      ) : null}
      {legend && legend.length > 0 ? (
        <ul
          className="mt-3 flex flex-wrap items-center justify-center gap-x-4 gap-y-1.5"
          style={{ gridColumn: "1 / -1", gridRow: 3 }}
        >
          {legend.map((item) => (
            <li key={item.label} className="flex items-center gap-1.5">
              <span
                aria-hidden="true"
                className="inline-block h-2 w-2 rounded-full"
                style={{ background: toneColor[item.tone] }}
              />
              {item.label}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

/** Horizontal rules at each y tick, drawn inside the plot's SVG. */
export function GridLines({ ticks }: { ticks: AxisTick[] }) {
  return (
    <g stroke="var(--chart-grid)" strokeWidth={1} fill="none">
      {ticks.map((tick) => (
        <line
          key={tick.at}
          x1={0}
          x2={100}
          y1={tick.at}
          y2={tick.at}
          vectorEffect="non-scaling-stroke"
        />
      ))}
    </g>
  );
}

/** The SVG every plot draws into. It stretches to the box, so shapes use the
 *  0-100 percent space and strokes opt out of the stretch. */
export function PlotSvg({ children }: { children: ReactNode }) {
  return (
    <svg
      aria-hidden="true"
      className="absolute inset-0 h-full w-full overflow-visible"
      viewBox="0 0 100 100"
      preserveAspectRatio="none"
    >
      {children}
    </svg>
  );
}

/** Tracks which data index the pointer is over. `point` charts snap to the
 *  nearest of `count` points spread edge to edge; `band` charts to the band
 *  under the pointer. A mouse or pen clears on leave; a tap keeps its tooltip
 *  until the reader taps somewhere else, since a finger has no hover to end. */
export function useHoverIndex(count: number, mode: "point" | "band") {
  const [index, setIndex] = useState<number | null>(null);
  const plotRef = useRef<HTMLDivElement>(null);

  const track = useCallback(
    (event: ReactPointerEvent<HTMLDivElement>) => {
      if (count <= 0) return;
      const box = event.currentTarget.getBoundingClientRect();
      if (box.width <= 0) return;
      const f = Math.min(1, Math.max(0, (event.clientX - box.left) / box.width));
      const next =
        mode === "point" ? Math.round(f * (count - 1)) : Math.min(count - 1, Math.floor(f * count));
      setIndex((current) => (current === next ? current : next));
    },
    [count, mode],
  );

  useEffect(() => {
    if (index === null) return;
    const dismiss = (event: PointerEvent) => {
      if (plotRef.current && !plotRef.current.contains(event.target as Node)) setIndex(null);
    };
    document.addEventListener("pointerdown", dismiss);
    return () => document.removeEventListener("pointerdown", dismiss);
  }, [index]);

  const handlers = {
    onPointerMove: track,
    onPointerDown: track,
    onPointerLeave: (event: ReactPointerEvent<HTMLDivElement>) => {
      if (event.pointerType !== "touch") setIndex(null);
    },
    // The browser cancels a touch once it becomes a scroll. That touch was
    // never a tap on the chart, so it should not leave a tooltip behind.
    onPointerCancel: () => setIndex(null),
  };

  return { index, plotRef, handlers };
}

/** The hover surface: fills the plot and reports horizontal position. A
 *  finger can still scroll the page and pinch to zoom from on top of it. */
export function HoverSurface({
  plotRef,
  handlers,
  children,
}: {
  plotRef: React.RefObject<HTMLDivElement | null>;
  handlers: ReturnType<typeof useHoverIndex>["handlers"];
  children?: ReactNode;
}) {
  return (
    <div ref={plotRef} className="absolute inset-0" style={{ touchAction: "pan-y pinch-zoom" }} {...handlers}>
      {children}
    </div>
  );
}

export type TooltipRow = { label?: string; value: string; tone?: Tone };

/** The quiet tooltip: a title and one line per series. It slides with the
 *  pointer from the plot's left edge to its right edge, so at any position it
 *  is wholly inside the plot. An earlier version sat beside the pointer and
 *  ran 42 px off a phone screen, which made the whole page scroll sideways. */
export function ChartTooltip({ at, title, rows }: { at: number; title: string; rows: TooltipRow[] }) {
  const style: CSSProperties = {
    left: `${at}%`,
    transform: `translateX(-${at}%)`,
    background: "var(--chart-tip-bg)",
    borderColor: "var(--chart-tip-border)",
  };
  return (
    <div
      role="status"
      className="pointer-events-none absolute top-1 z-10 max-w-full overflow-hidden whitespace-nowrap rounded-md border px-2.5 py-2 text-[11px] leading-4"
      style={style}
    >
      <p className="font-medium text-foreground">{title}</p>
      {rows.map((row, i) => (
        <p key={i} className="flex items-center gap-1.5">
          {row.tone ? (
            <span
              aria-hidden="true"
              className="inline-block h-1.5 w-1.5 rounded-full"
              style={{ background: toneColor[row.tone] }}
            />
          ) : null}
          {row.label ? `${row.label}: ${row.value}` : row.value}
        </p>
      ))}
    </div>
  );
}
