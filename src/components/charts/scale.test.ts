import { bandCentre, niceStep, pointX, tickIndexes, valueY, yTicks } from "@/components/charts/scale";

describe("chart scale", () => {
  it("picks round steps", () => {
    expect(niceStep(172_000)).toBe(50_000);
    expect(niceStep(43)).toBe(10);
    expect(niceStep(9.4)).toBe(2);
    expect(niceStep(1.1)).toBe(0.25);
    expect(niceStep(0)).toBe(1);
  });

  it("ticks run from zero to the first round value at or above the max", () => {
    expect(yTicks(172_000)).toEqual([0, 50_000, 100_000, 150_000, 200_000]);
    expect(yTicks(100)).toEqual([0, 20, 40, 60, 80, 100]);
    expect(yTicks(43)).toEqual([0, 10, 20, 30, 40, 50]);
    // An empty or all-zero series still gets an axis, never NaN or one tick.
    expect(yTicks(0)).toEqual([0, 1]);
  });

  it("never throws or runs away on input no chart should see", () => {
    // A throw here would unmount the chart, and once took the page with it.
    for (const bad of [Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY, -5, 5e-324]) {
      expect(yTicks(bad)).toEqual([0, 1]);
    }
    expect(yTicks(1e300).length).toBeLessThanOrEqual(21);
  });

  it("ticks carry no binary noise", () => {
    for (const tick of yTicks(0.7)) expect(String(tick).length).toBeLessThan(6);
  });

  it("thins x labels to an even stride that starts at the first", () => {
    expect(tickIndexes(24, 8)).toEqual([0, 3, 6, 9, 12, 15, 18, 21]);
    expect(tickIndexes(12, 12)).toEqual([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]);
    expect(tickIndexes(118, 10).length).toBeLessThanOrEqual(10);
    expect(tickIndexes(0, 10)).toEqual([]);
  });

  it("places points edge to edge and bands at their centres", () => {
    expect(pointX(0, 24)).toBe(0);
    expect(pointX(23, 24)).toBe(100);
    expect(pointX(0, 1)).toBe(50);
    expect(bandCentre(0, 4)).toBe(12.5);
    expect(bandCentre(3, 4)).toBe(87.5);
  });

  it("measures values down from the top of the plot", () => {
    expect(valueY(0, 200)).toBe(100);
    expect(valueY(200, 200)).toBe(0);
    expect(valueY(50, 200)).toBe(75);
    expect(valueY(5, 0)).toBe(100);
  });
});
