import { render, screen } from "@testing-library/react";
import { FlowsSection } from "@/components/flows/FlowsSection";
import { flows } from "@/data/stations";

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
    expect(chart.querySelectorAll("svg path[fill='none']")).toHaveLength(2);
    expect(chart).toHaveTextContent("Departures (draining)");
    expect(chart).toHaveTextContent("Returns (filling)");
    expect(screen.getByRole("button", { name: "Weekdays" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByRole("button", { name: "Weekends" })).toBeInTheDocument();
  });
});
