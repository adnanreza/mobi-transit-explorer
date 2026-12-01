import { render, screen } from "@testing-library/react";
import { StationDetailPanel } from "@/components/StationDetailPanel";
import { crashContext, longDate, meta } from "@/data";
import { stations, stationsAll } from "@/data/stations";

const station = stations[0];

describe("StationDetailPanel", () => {
  it("renders an empty state", () => {
    render(<StationDetailPanel station={null} />);

    expect(screen.getByText("Select a station")).toBeInTheDocument();
  });

  it("renders selected station details", () => {
    render(<StationDetailPanel station={station} />);

    expect(screen.getByRole("heading", { name: station.name })).toBeInTheDocument();
    expect(screen.getByText(station.area)).toBeInTheDocument();
    expect(screen.getByText(station.monthlyTrips.toLocaleString("en-CA"))).toBeInTheDocument();
  });

  it("renders top destinations", () => {
    render(<StationDetailPanel station={station} />);

    for (const destination of station.topDestinations) {
      expect(screen.getAllByText(destination).length).toBeGreaterThan(0);
    }
  });

  it("renders score progress", () => {
    render(<StationDetailPanel station={station} />);

    expect(screen.getByLabelText("Transit connector score")).toBeInTheDocument();
    expect(screen.getByText(`${station.connectorScore}/100`)).toBeInTheDocument();
  });

  it("renders crash context as a full sentence with count, radius, years, and casualties", () => {
    render(<StationDetailPanel station={station} />);

    const entry = crashContext.byStation[station.id];
    expect(entry.crashes).toBeGreaterThan(0); // fixture is the busiest station
    const { from, to } = crashContext.vintage;
    // The whole sentence, not a prefix: a wrong casualty number, a hardcoded
    // year, or a dropped vintage must all fail here.
    expect(
      screen.getByText(
        `${entry.crashes.toLocaleString("en-CA")} cyclist-involved crashes reported within ` +
          `${crashContext.radiusM} m, ${from} to ${to} ` +
          `(${entry.casualtyCrashes.toLocaleString("en-CA")} casualty crashes).`,
      ),
    ).toBeInTheDocument();
    expect(screen.getByText(/so the count is a floor/)).toBeInTheDocument();
    expect(screen.getByText(/all cyclists rather than Mobi riders/)).toBeInTheDocument();
    // the caveat must not claim a decomposition the data cannot support
    expect(
      screen.getByText(/may reflect more cycling, more\s+traffic, underlying risk, or a mixture/),
    ).toBeInTheDocument();
    expect(screen.getByText(/not comparable between docks/)).toBeInTheDocument();
  });

  it("renders an explicit zero state so none-reported cannot read as unmeasured", () => {
    const zero = stationsAll.find((s) => crashContext.byStation[s.id]?.crashes === 0);
    if (!zero) throw new Error("no zero-crash station in the artifact");
    render(<StationDetailPanel station={zero} />);

    const { from, to } = crashContext.vintage;
    expect(
      screen.getByText(
        `No cyclist-involved crashes reported within ${crashContext.radiusM} m, ${from} to ${to}.`,
      ),
    ).toBeInTheDocument();
  });

  it("distinguishes a dock the crash artifact does not cover from a measured zero", () => {
    // A station absent from byStation must say so rather than render nothing,
    // and must not borrow the zero-state wording.
    const uncovered = { ...station, id: "no-such-station" };
    render(<StationDetailPanel station={uncovered} />);

    const { from, to } = crashContext.vintage;
    expect(
      screen.getByText(`Crash data is not available for this dock, ${from} to ${to}.`),
    ).toBeInTheDocument();
    expect(screen.queryByText(/No cyclist-involved crashes reported/)).toBeNull();
  });

  it("says when Mobi no longer lists the station, and shows its 12-month total", () => {
    const offList = stationsAll.find((s) => s.offList);
    if (!offList) throw new Error("no off-list station in the artifact");
    render(<StationDetailPanel station={offList} />);

    expect(
      screen.getByText(
        `Not on Mobi's station list as of ${longDate(meta.stationList.asOf)}. ` +
          `Last trip ${longDate(offList.offList!.lastTrip)}.`,
      ),
    ).toBeInTheDocument();
    // a part-year station divided by 12 would read low
    expect(screen.getByText("Trips, last 12 months")).toBeInTheDocument();
    expect(
      screen.getByText(offList.trailing12Trips.toLocaleString("en-CA")),
    ).toBeInTheDocument();
    expect(screen.queryByText("Monthly trips")).toBeNull();
  });

  it("says nothing about the list for a station Mobi still lists", () => {
    expect(station.offList).toBeUndefined();
    render(<StationDetailPanel station={station} />);

    expect(screen.queryByText(/Not on Mobi's station list/)).toBeNull();
    expect(screen.getByText("Monthly trips")).toBeInTheDocument();
    expect(screen.queryByText("Trips, last 12 months")).toBeNull();
  });

  it("renders the station label badge", () => {
    render(<StationDetailPanel station={station} />);

    expect(screen.getByText(station.label)).toBeInTheDocument();
  });
});
