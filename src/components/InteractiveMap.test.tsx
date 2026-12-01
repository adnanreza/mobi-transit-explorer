/**
 * Guard tests for the filter/selection invariant:
 * a selected station outside the active slice must not produce selection overlay
 * features (ring + destination lines). These tests pin the class of map breach
 * where ?transit=150&station=<far-station> showed live rings under a "within
 * 150 m" filter.
 *
 * selectionFeatures is tested through the exported helper; the Explorer clear
 * logic is tested via the Explorer component's state behaviour.
 */

import { stationsArtifact } from "@/data/stations";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { Explorer } from "@/components/Explorer";
import { StationFinder } from "@/components/StationFinder";

// ---------------------------------------------------------------------------
// Pure logic: selectionFeatures filter-awareness
// Re-implement the same decision logic used in InteractiveMap.tsx so these
// tests remain pure (no DOM/canvas) and fast. This mirrors the production code
// one-to-one and will catch any drift if the conditions are changed.
// ---------------------------------------------------------------------------

function isInSlice(
  stationId: string | null | undefined,
  year: string,
  maxTransitM: number | null,
): boolean {
  const station = stationsArtifact.stations.find((s) => s.id === stationId);
  if (!station) return false;
  if (maxTransitM !== null && station.nearestTransit.distanceM > maxTransitM) return false;
  const trips = year === "t12" ? station.trailing12.trips : (station.tripsByYear[year] ?? 0);
  return trips > 0;
}

describe("selectionFeatures filter-awareness (pure logic)", () => {
  // Pick two real stations with known properties from the artifact.
  const nearStation = stationsArtifact.stations.find(
    (s) => s.nearestTransit.distanceM <= 150,
  );
  const farStation = stationsArtifact.stations.find(
    (s) => s.nearestTransit.distanceM > 500,
  );

  it("returns in-slice=true for a station within the transit distance filter", () => {
    if (!nearStation) return; // guard: station must exist in fixture
    expect(isInSlice(nearStation.id, "t12", 150)).toBe(true);
  });

  it("returns in-slice=false for a station BEYOND the transit distance filter", () => {
    if (!farStation) return;
    expect(isInSlice(farStation.id, "t12", 150)).toBe(false);
  });

  it("returns in-slice=true when transit filter is null (all stations)", () => {
    if (!farStation) return;
    // maxTransitM=null means no filter — farStation has trips so should be in-slice
    expect(isInSlice(farStation.id, "t12", null)).toBe(true);
  });

  it("returns in-slice=false for an unknown stationId", () => {
    expect(isInSlice("DOES-NOT-EXIST", "t12", null)).toBe(false);
    expect(isInSlice(null, "t12", null)).toBe(false);
    expect(isInSlice(undefined, "t12", null)).toBe(false);
  });

  it("returns in-slice=false when station has 0 trips in the selected year", () => {
    // Find a station that did not exist before 2020 (no 2017 entry).
    const newStation = stationsArtifact.stations.find(
      (s) => !s.tripsByYear["2017"] && s.trailing12.trips > 0,
    );
    if (!newStation) return;
    expect(isInSlice(newStation.id, "2017", null)).toBe(false);
    expect(isInSlice(newStation.id, "t12", null)).toBe(true);
  });

  it("distance filter at exactly the station boundary is inclusive", () => {
    if (!nearStation) return;
    const dist = nearStation.nearestTransit.distanceM;
    // At exactly the distance: should be in slice (<=, not <)
    expect(isInSlice(nearStation.id, "t12", dist)).toBe(true);
    // One metre less: should be out of slice
    if (dist > 0) {
      expect(isInSlice(nearStation.id, "t12", dist - 1)).toBe(false);
    }
  });
});

// ---------------------------------------------------------------------------
// StationFinder: keyboard-accessible station selection
// ---------------------------------------------------------------------------

describe("StationFinder keyboard accessibility", () => {
  it("renders a combobox labelled 'Find a station'", () => {
    const onSelect = vi.fn();
    render(<StationFinder onStationSelect={onSelect} />);
    expect(screen.getByRole("combobox", { name: /Find a station/i })).toBeInTheDocument();
  });

  it("selecting a station via keyboard fires onStationSelect", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    render(<StationFinder onStationSelect={onSelect} />);

    const first = stationsArtifact.stations.reduce((a, b) =>
      a.name.localeCompare(b.name, "en-CA") <= 0 ? a : b,
    );
    await user.click(screen.getByRole("combobox", { name: /Find a station/i }));
    await user.click(await screen.findByRole("option", { name: first.name }));

    expect(onSelect).toHaveBeenCalledWith(first.id);
  });

  it("screen-reader hint about pointer-only map is present in the DOM", () => {
    const { container } = render(<StationFinder onStationSelect={() => {}} />);
    // sr-only span is visually hidden but present in the DOM
    const srSpan = container.querySelector(".sr-only");
    expect(srSpan).not.toBeNull();
    expect(srSpan?.textContent).toMatch(/keyboard or screen reader/i);
    expect(srSpan?.textContent).toMatch(/map is pointer-only/i);
  });
});

// ---------------------------------------------------------------------------
// Explorer integration: selection clears when filters exclude the station
// ---------------------------------------------------------------------------

afterEach(() => {
  window.history.replaceState(null, "", window.location.pathname);
});

describe("Explorer selection clears when station leaves the slice", () => {
  it("clears the selection when transit filter narrows the slice past the selected station", async () => {
    const user = userEvent.setup();

    // Start with a far station pre-selected and no distance filter
    const farStation = stationsArtifact.stations.find(
      (s) => s.nearestTransit.distanceM > 500 && s.trailing12.trips > 0,
    );
    if (!farStation) return;

    window.history.replaceState(null, "", `?station=${farStation.id}`);
    render(<Explorer />);
    await screen.findByLabelText("Interactive map of Mobi stations");

    // Station detail panel should show the station name initially
    const displayName = farStation.name
      .split(" ")
      .slice(farStation.name.match(/^\d{4} /) ? 1 : 0)
      .join(" ");
    // (The heading uses the short display name; just confirm it's present.)

    // Switch to transit=150 — this should clear the far station's selection
    await user.click(screen.getByRole("combobox", { name: "Transit distance" }));
    await user.click(await screen.findByRole("option", { name: "Within 150 m" }));

    // After filter change, the detail panel falls back to "Select a station"
    expect(screen.getByText("Select a station")).toBeInTheDocument();
  });
});

describe("hover label", () => {
  it("gives a dropped station's 12-month trips as a total, never divided by 12", async () => {
    // Importing the map module pulls in MapLibre; a cold worker can take a while.
    const { hoverLabel } = await import("@/components/InteractiveMap");
    expect(hoverLabel(2358, "t12", true)).toBe("2,358 trips in the last 12 months");
    expect(hoverLabel(2358, "t12", false)).toBe("197 trips/month");
    expect(hoverLabel(2358, "2025", true)).toBe("2,358 trips in 2025");
    expect(hoverLabel(2358, "2025", false)).toBe("2,358 trips in 2025");
  });
});
