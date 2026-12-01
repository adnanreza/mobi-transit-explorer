import { render, screen } from "@testing-library/react";
import { vi } from "vitest";
import { FlowsSection } from "@/components/flows/FlowsSection";

// Every station marked as dropped from Mobi's list, so the part-year note is
// tested on the page without depending on any station being off the list in
// today's data (spec 054 review).
vi.mock("@/data/stations", async (importOriginal) => {
  const mod = await importOriginal<typeof import("@/data/stations")>();
  return {
    ...mod,
    stationsArtifact: {
      ...mod.stationsArtifact,
      stations: mod.stationsArtifact.stations.map((s) => ({
        ...s,
        offList: { lastListed: "2026-07-21", missingSince: "2026-11-30", lastTrip: "2026-09-30" },
      })),
    },
  };
});

describe("FlowsSection for a station Mobi no longer lists", () => {
  it("says the hourly averages count the days it was closed, under the chart", () => {
    render(<FlowsSection />);

    const note = screen.getByText(
      "Mobi no longer lists this station. Its hourly averages are spread over every day " +
        "in the 12 months, including days it was closed.",
    );
    const chart = screen.getByRole("img", {
      name: /average departures and returns per hour on a typical weekday$/,
    });
    // after the chart in reading order
    expect(chart.compareDocumentPosition(note) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});
