import { render, screen } from "@testing-library/react";
import { FlowsSection } from "@/components/flows/FlowsSection";
import { flows } from "@/data/stations";
import { morningImporters, stationDayProfile } from "@/components/flows/flowsContent";
import { valueY, yTicks } from "@/components/charts/scale";

describe("FlowsSection", () => {
  it("renders the implied rebalancing headline from data", () => {
    render(<FlowsSection />);

    // The headline is split into text nodes; match the inferred count by regex
    expect(
      screen.getByText(
        new RegExp(
          `estimated ${flows.networkDailyRebalancing.toLocaleString("en-CA")} bikes a day`,
        ),
      ),
    ).toBeInTheDocument();
  });

  it("renders both ranked lists", () => {
    render(<FlowsSection />);

    expect(screen.getByText("Filling up on weekday mornings")).toBeInTheDocument();
    expect(screen.getByText("Draining on weekday evenings")).toBeInTheDocument();
  });

  it("renders the station flow explorer with day-type toggle", () => {
    render(<FlowsSection />);

    // The chart is real markup now: two lines (departures, returns), each
    // with its wash, under a label that names the station and the day type.
    const chart = screen.getByRole("img", {
      name: /average departures and returns per hour on a typical weekday$/,
    });
    const [departures, returns] = [...chart.querySelectorAll("svg path[fill='none']")];
    expect(chart.querySelectorAll("svg path[fill='none']")).toHaveLength(2);
    expect(chart).toHaveTextContent("Departures (draining)");
    expect(chart).toHaveTextContent("Returns (filling)");
    // Departures are the grey line and returns the blue one, and each ends
    // where its own last hour is. Swapping the two series must fail here.
    const station = morningImporters(flows, 1)[0].id;
    const profile = stationDayProfile(station, "weekday")!;
    const ticks = yTicks(Math.max(...profile.dep, ...profile.ret));
    const top = ticks[ticks.length - 1];
    const end = (path: Element) => {
      const pairs = [...path.getAttribute("d")!.matchAll(/(-?[\d.]+),(-?[\d.]+)/g)];
      return Number(pairs[pairs.length - 1][2]);
    };
    const y = (value: number) => Math.round(valueY(value, top) * 100) / 100;
    expect(departures.getAttribute("stroke")).toBe("var(--chart-gray-strong)");
    expect(returns.getAttribute("stroke")).toBe("var(--chart-blue)");
    expect(end(departures)).toBe(y(profile.dep[23]));
    expect(end(returns)).toBe(y(profile.ret[23]));
    expect(profile.dep.join()).not.toBe(profile.ret.join());
    expect(screen.getByRole("button", { name: "Weekdays" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByRole("button", { name: "Weekends" })).toBeInTheDocument();
  });
});
