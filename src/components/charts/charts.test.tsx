import { fireEvent, render, screen } from "@testing-library/react";
import { BarChart } from "@/components/charts/BarChart";
import { LineChart } from "@/components/charts/LineChart";
import { MiniTrendChart } from "@/components/charts/MiniTrendChart";
import { RankBars } from "@/components/charts/RankBars";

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
});

describe("MiniTrendChart", () => {
  it("is a labelled inline graphic with a line and its wash", () => {
    render(<MiniTrendChart data={[3, 5, 4, 8]} ariaLabel="Yearly trip trend chart" />);
    const chart = screen.getByRole("img", { name: "Yearly trip trend chart" });
    expect(chart.tagName.toLowerCase()).toBe("svg");
    expect(chart.querySelectorAll("path")).toHaveLength(2);
  });
});
