import { fireEvent, render, screen } from "@testing-library/react";
import { BarChart } from "@/components/charts/BarChart";
import { LineChart } from "@/components/charts/LineChart";
import { MiniTrendChart } from "@/components/charts/MiniTrendChart";
import { RankBars } from "@/components/charts/RankBars";
import { pointX, valueY } from "@/components/charts/scale";

// The last coordinate pair of a path: where the line ends.
function pathEnd(d: string): [number, number] {
  const pairs = [...d.matchAll(/(-?[\d.]+),(-?[\d.]+)/g)];
  const last = pairs[pairs.length - 1];
  return [Number(last[1]), Number(last[2])];
}

// jsdom has no layout, so give the hover surface a box to measure against.
function withBox(el: Element, width = 200) {
  el.getBoundingClientRect = () =>
    ({ left: 0, top: 0, width, height: 100, right: width, bottom: 100, x: 0, y: 0, toJSON: () => ({}) }) as DOMRect;
}

const hoverSurface = (container: HTMLElement) => container.querySelector("[style*='touch-action']")!;

describe("LineChart", () => {
  const labels = ["Jan", "Feb", "Mar", "Apr", "May"];
  const series = [
    { label: "Weekday", values: [10, 20, 40, 20, 10], tone: "grayStrong" as const, fill: true },
    { label: "Weekend", values: [5, 10, null, 10, 5], tone: "blue" as const },
  ];

  it("draws a line per series, a wash for filled ones, and both axes", () => {
    const { container } = render(<LineChart labels={labels} series={series} legend />);
    expect(container.querySelector("canvas")).toBeNull();
    expect(container.querySelectorAll("svg path[fill='none']")).toHaveLength(2);
    expect(container.querySelectorAll("svg path[stroke='none']")).toHaveLength(1);
    // y axis runs 0 to the first round value above the data (40)
    expect(screen.getByText("0")).toBeInTheDocument();
    expect(screen.getByText("40")).toBeInTheDocument();
    for (const label of labels) expect(screen.getByText(label)).toBeInTheDocument();
    expect(screen.getByText("Weekday")).toBeInTheDocument();
    expect(screen.getByText("Weekend")).toBeInTheDocument();
  });

  it("puts each line where its values are, in its own colour", () => {
    // Guards the mapping from data to ink: a test that only counts paths
    // passes with every line shifted, flipped or painted the wrong colour.
    const { container } = render(<LineChart labels={labels} series={series} />);
    const [weekday, weekend] = [...container.querySelectorAll("svg path[fill='none']")];
    expect(weekday.getAttribute("stroke")).toBe("var(--chart-gray-strong)");
    expect(weekend.getAttribute("stroke")).toBe("var(--chart-blue)");
    // axis top is 40, so the last weekday value (10) sits three quarters down
    expect(weekday.getAttribute("d")!.startsWith(`M${pointX(0, 5)},${valueY(10, 40)}`)).toBe(true);
    expect(pathEnd(weekday.getAttribute("d")!)).toEqual([pointX(4, 5), valueY(10, 40)]);
    expect(pathEnd(weekend.getAttribute("d")!)).toEqual([pointX(4, 5), valueY(5, 40)]);
    // the peak (40 at March) touches the top of the plot
    expect(weekday.getAttribute("d")).toContain(`${pointX(2, 5)},${valueY(40, 40)}`);
  });

  it("draws a one-point series as a dot", () => {
    const { container } = render(<LineChart labels={["2026"]} series={[{ values: [7], tone: "blue" }]} />);
    const line = container.querySelector("svg path[fill='none']")!;
    expect(line.getAttribute("d")).toMatch(/^M50,[\d.]+L50,[\d.]+$/);
    expect(line.getAttribute("stroke-linecap")).toBe("round");
  });

  it("keeps the tooltip inside the plot at every position", () => {
    // Anchored beside the pointer it ran 42 px off a 390 px phone and made
    // the page scroll sideways. It now slides from edge to edge.
    const { container } = render(<LineChart labels={labels} series={series} />);
    const surface = hoverSurface(container);
    withBox(surface);
    for (const [x, at] of [[0, 0], [100, 50], [200, 100]]) {
      fireEvent.pointerMove(surface, { clientX: x, pointerType: "mouse" });
      const tip = screen.getByRole("status");
      expect(tip.style.left).toBe(`${at}%`);
      expect(tip.style.transform).toBe(`translateX(-${at}%)`);
    }
  });

  it("lets a finger scroll and pinch from on top of the chart, and drops the tooltip of a touch that became a scroll", () => {
    const { container } = render(<LineChart labels={labels} series={series} />);
    const surface = hoverSurface(container) as HTMLElement;
    expect(surface.style.touchAction).toBe("pan-y pinch-zoom");
    withBox(surface);
    fireEvent.pointerDown(surface, { clientX: 100, pointerType: "touch" });
    expect(screen.getByRole("status")).toBeInTheDocument();
    fireEvent.pointerCancel(surface, { pointerType: "touch" });
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("labels chosen points with a shortened label, and spreads labels edge to edge", () => {
    const months = ["2024-11", "2024-12", "2025-01", "2025-02", "2025-03"];
    const { container } = render(
      <LineChart
        labels={months}
        series={[{ values: [1, 2, 3, 4, 5], tone: "blue" }]}
        xTicks={[2]}
        tickLabel={(m) => m.slice(0, 4)}
      />,
    );
    const tick = screen.getByText("2025");
    expect(tick.style.left).toBe("50%");
    expect(tick.style.transform).toBe("translateX(-50%)");
    expect(screen.queryByText("2024-11")).toBeNull();
    // the tooltip still names the full month
    const surface = hoverSurface(container);
    withBox(surface);
    fireEvent.pointerMove(surface, { clientX: 100, pointerType: "mouse" });
    expect(screen.getByRole("status")).toHaveTextContent("2025-01");
  });

  it("breaks the line at a gap rather than drawing through it", () => {
    const { container } = render(<LineChart labels={labels} series={series} />);
    const weekend = container.querySelectorAll("svg path[fill='none']")[1].getAttribute("d")!;
    expect(weekend.match(/M/g)).toHaveLength(2);
  });

  it("shows the nearest point's values on hover and skips a series with no value there", () => {
    const { container } = render(<LineChart labels={labels} series={series} />);
    const surface = hoverSurface(container);
    withBox(surface);
    // halfway across five points is the third (March), where Weekend has a gap
    fireEvent.pointerMove(surface, { clientX: 100, pointerType: "mouse" });
    const tip = screen.getByRole("status");
    expect(tip).toHaveTextContent("Mar");
    expect(tip).toHaveTextContent("Weekday: 40");
    expect(tip).not.toHaveTextContent("Weekend");
    fireEvent.pointerLeave(surface, { pointerType: "mouse" });
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("keeps a touch tooltip until the reader taps elsewhere", () => {
    const { container } = render(<LineChart labels={labels} series={series} />);
    const surface = hoverSurface(container);
    withBox(surface);
    fireEvent.pointerDown(surface, { clientX: 0, pointerType: "touch" });
    fireEvent.pointerLeave(surface, { pointerType: "touch" });
    expect(screen.getByRole("status")).toHaveTextContent("Jan");
    fireEvent.pointerDown(document.body);
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("formats axis and tooltip values with the caller's formatter", () => {
    const { container } = render(
      <LineChart labels={labels} series={[series[0]]} formatValue={(v) => `${v}%`} />,
    );
    expect(screen.getByText("40%")).toBeInTheDocument();
    const surface = hoverSurface(container);
    withBox(surface);
    fireEvent.pointerMove(surface, { clientX: 200, pointerType: "mouse" });
    expect(screen.getByRole("status")).toHaveTextContent("Weekday: 10%");
  });

  it("says so in words when there is nothing to chart", () => {
    const { container } = render(<LineChart labels={[]} series={[{ values: [], tone: "blue" }]} />);
    expect(screen.getByText("No data to chart here yet.")).toBeInTheDocument();
    expect(container.querySelector("svg")).toBeNull();
  });
});

describe("BarChart", () => {
  it("draws one bar per value, scaled to the axis", () => {
    const { container } = render(
      <BarChart labels={["a", "b", "c", "d"]} values={[50, 100, 0, 25]} tones={["gray", "blue", "gray", "gray"]} />,
    );
    const bars = [...container.querySelectorAll("svg rect")];
    expect(bars).toHaveLength(4);
    expect(bars.map((bar) => Number(bar.getAttribute("height")))).toEqual([50, 100, 0, 25]);
    // every bar stands on the baseline (y + height is the bottom of the plot)
    for (const bar of bars) {
      expect(Number(bar.getAttribute("y")) + Number(bar.getAttribute("height"))).toBe(100);
    }
    expect(bars.map((bar) => bar.getAttribute("fill"))).toEqual([
      "var(--chart-gray)",
      "var(--chart-blue)",
      "var(--chart-gray)",
      "var(--chart-gray)",
    ]);
    expect(bars[1].getAttribute("fill")).toBe("var(--chart-blue)");
    // bars sit side by side without overlapping
    const edges = bars.map((bar) => [Number(bar.getAttribute("x")), Number(bar.getAttribute("width"))]);
    for (let i = 1; i < edges.length; i += 1) {
      expect(edges[i][0]).toBeGreaterThanOrEqual(edges[i - 1][0] + edges[i - 1][1]);
    }
  });

  it("names the hovered bar", () => {
    const { container } = render(
      <BarChart labels={["a", "b", "c", "d"]} values={[50, 100, 0, 25]} tones={["gray", "blue", "gray", "gray"]} />,
    );
    const surface = hoverSurface(container);
    withBox(surface);
    fireEvent.pointerMove(surface, { clientX: 60, pointerType: "mouse" }); // second of four bands
    expect(screen.getByRole("status")).toHaveTextContent("b100");
  });

  it("respects a fixed axis top and can hide its x labels", () => {
    render(
      <BarChart labels={["a", "b"]} values={[40, 60]} tones={["gray", "gray"]} yMax={100} hideX formatValue={(v) => `${v}%`} />,
    );
    // (the widest label is also set once invisibly, to size the axis column)
    expect(screen.getAllByText("100%").length).toBeGreaterThan(0);
    expect(screen.queryByText("120%")).toBeNull();
    expect(screen.queryByText("a")).toBeNull();
  });

  it("says so in words when there is nothing to chart", () => {
    render(<BarChart labels={[]} values={[]} tones={[]} />);
    expect(screen.getByText("No data to chart here yet.")).toBeInTheDocument();
  });
});

describe("RankBars", () => {
  const rows = [
    { label: "Stanley Park", value: 80, tone: "blue" as const },
    { label: "Main Street", value: 40, tone: "gray" as const },
  ];

  it("sizes each bar against the shared axis and labels it", () => {
    const { container } = render(<RankBars rows={rows} valueLabel="Departures" />);
    const bars = [...container.querySelectorAll<HTMLElement>("[data-bar]")];
    // the leader sets the scale with 4% headroom, so it nearly fills the track
    const widths = bars.map((bar) => Number.parseFloat(bar.style.width));
    expect(widths[0]).toBeCloseTo(100 / 1.04, 3);
    expect(widths[1]).toBeCloseTo(widths[0] / 2, 3);
    expect(screen.getByText("Stanley Park")).toBeInTheDocument();
    expect(screen.getByText("Main Street")).toBeInTheDocument();
  });

  it("shows the value of the row under the pointer", () => {
    const { container } = render(<RankBars rows={rows} valueLabel="Departures" />);
    fireEvent.pointerEnter(container.querySelectorAll("[data-bar]")[1].closest("li")!);
    expect(screen.getByRole("status")).toHaveTextContent("Departures: 40");
  });

  it("puts a tapped tooltip away when the reader taps elsewhere", () => {
    const { container } = render(<RankBars rows={rows} valueLabel="Departures" />);
    const row = container.querySelectorAll("[data-bar]")[0].closest("li") as HTMLElement;
    expect(row.style.touchAction).toBe("pan-y pinch-zoom");
    fireEvent.pointerDown(row, { pointerType: "touch" });
    expect(screen.getByRole("status")).toBeInTheDocument();
    fireEvent.pointerDown(document.body);
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("keeps its axis labels short enough to sit side by side on a phone", () => {
    render(
      <RankBars
        rows={[
          { label: "a", value: 30_500, tone: "blue" },
          { label: "b", value: 12_000, tone: "gray" },
        ]}
        valueLabel="Departures"
      />,
    );
    for (const label of ["0", "10K", "20K", "30K"]) expect(screen.getByText(label)).toBeInTheDocument();
    expect(screen.queryByText("40K")).toBeNull();
  });
});

describe("MiniTrendChart", () => {
  it("is a labelled inline graphic with a line and its wash", () => {
    render(<MiniTrendChart data={[3, 5, 4, 8]} ariaLabel="Yearly trip trend chart" />);
    const chart = screen.getByRole("img", { name: "Yearly trip trend chart" });
    expect(chart.tagName.toLowerCase()).toBe("svg");
    expect(chart.querySelectorAll("path")).toHaveLength(2);
  });
});
