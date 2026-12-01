// Axis arithmetic for the SVG charts. Everything a chart draws is placed in
// percent of its plot box, so nothing here needs to know a pixel size.

/** A round step (1, 2, 2.5 or 5 times a power of ten) that splits `max` into
 *  about `target` intervals. */
export function niceStep(max: number, target = 5): number {
  if (!(max > 0) || !Number.isFinite(max)) return 1;
  const raw = max / target;
  const power = 10 ** Math.floor(Math.log10(raw));
  const fraction = raw / power;
  const nice = fraction <= 1 ? 1 : fraction <= 2 ? 2 : fraction <= 2.5 ? 2.5 : fraction <= 5 ? 5 : 10;
  return nice * power;
}

/** Tick values from zero up to the first round value at or above `max`. The
 *  last tick is the top of the plot. */
export function yTicks(max: number, target = 5): number[] {
  // A chart is handed whatever the data holds. Nothing finite and positive
  // to scale to (an empty series, NaN, Infinity, a denormal) gets a plain
  // unit axis; throwing here would take the page down with the chart.
  const step = niceStep(max, target);
  if (!(max > 0) || !Number.isFinite(max) || !(step > 0) || !Number.isFinite(step)) return [0, 1];
  const count = Math.min(20, Math.max(1, Math.ceil(max / step - 1e-9)));
  // toPrecision trims binary noise (0.1 * 3) without rounding real values.
  return Array.from({ length: count + 1 }, (_, i) => Number((i * step).toPrecision(12)));
}

/** Which of `count` evenly spaced labels to print so at most `maxTicks` show.
 *  Always starts at the first label and keeps an even stride. */
export function tickIndexes(count: number, maxTicks: number): number[] {
  if (count <= 0) return [];
  const stride = Math.max(1, Math.ceil(count / Math.max(1, maxTicks)));
  const out: number[] = [];
  for (let i = 0; i < count; i += stride) out.push(i);
  return out;
}

/** Horizontal position, in percent, of point `index` among `count` points
 *  spread edge to edge (a line chart's x). One point sits in the middle. */
export function pointX(index: number, count: number): number {
  return count > 1 ? (index / (count - 1)) * 100 : 50;
}

/** Centre, in percent, of band `index` among `count` equal bands (a bar
 *  chart's x). */
export function bandCentre(index: number, count: number): number {
  return count > 0 ? ((index + 0.5) / count) * 100 : 50;
}

/** Vertical position, in percent from the top, of `value` on a zero-based
 *  axis that tops out at `top`. */
export function valueY(value: number, top: number): number {
  return top > 0 ? 100 - (value / top) * 100 : 100;
}
