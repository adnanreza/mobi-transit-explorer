import { render, screen } from "@testing-library/react";
import { FlowsSection } from "@/components/flows/FlowsSection";
import { flows } from "@/data/flows";
import { stationsArtifact } from "@/data/stations";
import { morningImporters, partYearNote, stationDayProfile } from "@/components/flows/flowsContent";
import { valueY, yTicks } from "@/components/charts/scale";

const PART_YEAR =
  "Mobi no longer lists this station. Its hourly averages are spread over every day " +
  "in the 12 months, including days it was closed.";

describe("partYearNote", () => {
  it("speaks only for a station Mobi no longer lists", () => {
    const fixture = [
      { id: "9001", offList: { lastListed: "2026-07-21", missingSince: "2026-11-30", lastTrip: "2026-09-30" } },
      { id: "9002" },
    ];
    expect(partYearNote("9001", fixture)).toBe(PART_YEAR);
    expect(partYearNote("9002", fixture)).toBeNull();
    expect(partYearNote("no-such-station", fixture)).toBeNull();
  });
});

describe("FlowsSection", () => {
  it("adds the part-year note under the chart only for a dropped station", () => {
    // The default station is the top morning importer; the note follows its
    // list status in the artifact, whatever that is today. The note itself
    // is tested with every station dropped in FlowsSection.offList.test.tsx.
    render(<FlowsSection />);
    const shown = morningImporters(flows, 1)[0].id;
    const dropped = Boolean(stationsArtifact.stations.find((s) => s.id === shown)?.offList);
    expect(screen.queryByText(PART_YEAR) !== null).toBe(dropped);
  });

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
