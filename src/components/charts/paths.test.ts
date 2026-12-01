import { areaPath, linePath, runs, type Point } from "@/components/charts/paths";

// Pull every coordinate pair out of a path so tests can reason about where
// the curve goes, not just what the string looks like.
function coords(d: string): Point[] {
  return [...d.matchAll(/(-?[\d.]+),(-?[\d.]+)/g)].map((m) => [Number(m[1]), Number(m[2])] as const);
}

describe("chart paths", () => {
  it("splits a series at its gaps", () => {
    expect(runs([[0, 1], [1, 2], null, [3, 4], null, null, [5, 6]])).toEqual([
      [[0, 1], [1, 2]],
      [[3, 4]],
      [[5, 6]],
    ]);
  });

  it("draws one subpath per unbroken run", () => {
    const d = linePath([[0, 10], [50, 20], null, [60, 5], [100, 30]]);
    expect(d.match(/M/g)).toHaveLength(2);
    expect(d.startsWith("M0,10")).toBe(true);
  });

  it("passes through every data point", () => {
    const points: Point[] = [[0, 80], [25, 20], [50, 60], [75, 10], [100, 90]];
    const ends = [...linePath(points).matchAll(/C[^C]*? (-?[\d.]+),(-?[\d.]+)(?=C|$)/g)].map(
      (m) => [Number(m[1]), Number(m[2])],
    );
    expect(ends).toEqual(points.slice(1).map(([x, y]) => [x, y]));
  });

  it("never curves past the data: no peak or dip the series lacks", () => {
    // A spike between flat stretches is where a naive spline overshoots.
    const points: Point[] = [[0, 90], [20, 90], [40, 10], [60, 90], [80, 90], [100, 50]];
    const ys = coords(linePath(points)).map(([, y]) => y);
    expect(Math.min(...ys)).toBeGreaterThanOrEqual(10);
    expect(Math.max(...ys)).toBeLessThanOrEqual(90);
  });

  it("closes an area down to the baseline at both ends", () => {
    const d = areaPath([[0, 40], [50, 20], [100, 60]]);
    expect(d.startsWith("M0,100L0,40")).toBe(true);
    expect(d.endsWith("L100,100Z")).toBe(true);
  });

  it("draws a lone point as a dot, not as nothing", () => {
    // A move with nowhere to go paints nothing. A zero-length segment under a
    // round line cap paints a dot, so a one-month series is still visible.
    expect(linePath([[50, 20]])).toBe("M50,20L50,20");
    expect(linePath([[0, 10], null, [50, 20], null, [100, 30]])).toContain("M50,20L50,20");
  });

  it("gives a lone point no area and an empty series no path", () => {
    expect(areaPath([[50, 20]])).toBe("");
    expect(linePath([])).toBe("");
    expect(linePath([null, null])).toBe("");
  });
});
