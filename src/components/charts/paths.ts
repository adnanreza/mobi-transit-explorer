// SVG path builders. Points are in the plot's percent space (0-100 on both
// axes, y measured from the top). A null point is a gap: the line stops and
// starts again on the far side.

export type Point = readonly [x: number, y: number];

const fmt = (n: number) => String(Math.round(n * 100) / 100);

// Monotone cubic interpolation (Fritsch-Carlson, the rule d3's curveMonotoneX
// uses). It rounds the corners of a series without ever curving past a data
// point, so a smoothed line cannot show a peak or a dip the data lacks.
function tangent(p0: Point, p1: Point, p2: Point): number {
  const h0 = p1[0] - p0[0];
  const h1 = p2[0] - p1[0];
  const s0 = h0 ? (p1[1] - p0[1]) / h0 : 0;
  const s1 = h1 ? (p2[1] - p1[1]) / h1 : 0;
  const p = h0 + h1 ? (s0 * h1 + s1 * h0) / (h0 + h1) : 0;
  return (Math.sign(s0) + Math.sign(s1)) * Math.min(Math.abs(s0), Math.abs(s1), 0.5 * Math.abs(p)) || 0;
}

function endTangent(p0: Point, p1: Point, t: number): number {
  const h = p1[0] - p0[0];
  return h ? (3 * (p1[1] - p0[1])) / h / 2 - t / 2 : t;
}

/** The curve through one unbroken run of points, without its leading move. */
function curveThrough(run: Point[]): string {
  // One point on its own: a zero-length segment, which a round line cap
  // draws as a dot. A bare move would draw nothing at all.
  if (run.length === 1) return `L${fmt(run[0][0])},${fmt(run[0][1])}`;
  if (run.length < 2) return "";
  if (run.length === 2) return `L${fmt(run[1][0])},${fmt(run[1][1])}`;
  const t: number[] = new Array(run.length).fill(0);
  for (let i = 1; i < run.length - 1; i += 1) t[i] = tangent(run[i - 1], run[i], run[i + 1]);
  t[0] = endTangent(run[0], run[1], t[1]);
  t[run.length - 1] = endTangent(run[run.length - 2], run[run.length - 1], t[run.length - 2]);
  let d = "";
  for (let i = 0; i < run.length - 1; i += 1) {
    const [x0, y0] = run[i];
    const [x1, y1] = run[i + 1];
    const dx = (x1 - x0) / 3;
    d += `C${fmt(x0 + dx)},${fmt(y0 + dx * t[i])} ${fmt(x1 - dx)},${fmt(y1 - dx * t[i + 1])} ${fmt(x1)},${fmt(y1)}`;
  }
  return d;
}

/** Unbroken runs of points, split wherever the series has a gap. */
export function runs(points: readonly (Point | null)[]): Point[][] {
  const out: Point[][] = [];
  let current: Point[] = [];
  for (const point of points) {
    if (point === null) {
      if (current.length) out.push(current);
      current = [];
    } else {
      current.push(point);
    }
  }
  if (current.length) out.push(current);
  return out;
}

/** A smoothed line through the points, broken at gaps. */
export function linePath(points: readonly (Point | null)[]): string {
  return runs(points)
    .map((run) => `M${fmt(run[0][0])},${fmt(run[0][1])}${curveThrough(run)}`)
    .join("");
}

/** The same line closed down to the baseline, for a filled area. */
export function areaPath(points: readonly (Point | null)[], baseY = 100): string {
  return runs(points)
    .filter((run) => run.length > 1)
    .map(
      (run) =>
        `M${fmt(run[0][0])},${fmt(baseY)}L${fmt(run[0][0])},${fmt(run[0][1])}${curveThrough(run)}` +
        `L${fmt(run[run.length - 1][0])},${fmt(baseY)}Z`,
    )
    .join("");
}
