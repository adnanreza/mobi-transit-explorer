import { render, screen } from "@testing-library/react";
import { StationDetailPanel } from "@/components/StationDetailPanel";
import { crashContext, longDate, meta } from "@/data";
import { stations, stationsAll, stationsArtifact } from "@/data/stations";
import type { MobiStation } from "@/types";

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

  // A station Mobi has dropped, made from a listed one, so these tests do not
  // depend on any station being off the list in today's data.
  const dropped: MobiStation = {
    ...station,
    offList: { lastListed: "2026-07-21", missingSince: "2026-11-30", lastTrip: "2026-09-30" },
  };

  it("says when Mobi no longer lists the station, and shows its 12-month total", () => {
    render(<StationDetailPanel station={dropped} />);

    expect(
      screen.getByText(
        `Not on Mobi's station list as of ${longDate(meta.stationList.asOf)}. ` +
          "Last trip September 30, 2026.",
      ),
    ).toBeInTheDocument();
    // a part-year station divided by 12 would read low
    expect(screen.getByText("Trips, last 12 months")).toBeInTheDocument();
    // checked against the raw artifact, not the adapter the panel reads
    const raw = stationsArtifact.stations.find((s) => s.id === station.id)!;
    expect(screen.getByText(raw.trailing12.trips.toLocaleString("en-CA"))).toBeInTheDocument();
    expect(screen.queryByText("Monthly trips")).toBeNull();
  });

  it("heads a dropped station's panel with the list, not a rule label", () => {
    render(<StationDetailPanel station={dropped} />);

    expect(screen.getByText("Off Mobi's current list")).toBeInTheDocument();
    expect(screen.queryByText(station.label)).toBeNull();
  });

  // Decided from the raw artifact, not the adapter: an adapter that dropped
  // offList must fail this test, not skip it.
  it.skipIf(!stationsArtifact.stations.some((s) => s.offList))(
    "an off-list station from the artifact shows its note and total",
    () => {
      const rawId = stationsArtifact.stations.find((s) => s.offList)!.id;
      const offList = stationsAll.find((s) => s.id === rawId)!;
      render(<StationDetailPanel station={offList} />);

      expect(screen.getByText("Off Mobi's current list")).toBeInTheDocument();
      expect(
        screen.getByText(
          `Not on Mobi's station list as of ${longDate(meta.stationList.asOf)}. ` +
            `Last trip ${longDate(stationsArtifact.stations.find((s) => s.id === rawId)!.offList!.lastTrip)}.`,
        ),
      ).toBeInTheDocument();
      const raw = stationsArtifact.stations.find((s) => s.id === offList.id)!;
      expect(screen.getByText(raw.trailing12.trips.toLocaleString("en-CA"))).toBeInTheDocument();
    },
  );

  it("says nothing about the list for a station Mobi still lists", () => {
    expect(station.offList).toBeUndefined();
    render(<StationDetailPanel station={station} />);

    expect(screen.queryByText(/Not on Mobi's station list/)).toBeNull();
    expect(screen.queryByText("Off Mobi's current list")).toBeNull();
    expect(screen.getByText("Monthly trips")).toBeInTheDocument();
    expect(screen.queryByText("Trips, last 12 months")).toBeNull();
  });

  it("renders the station label badge", () => {
    render(<StationDetailPanel station={station} />);

    expect(screen.getByText(station.label)).toBeInTheDocument();
  });
});
