import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Explorer } from "@/components/Explorer";
import { lastCompleteYear, meta } from "@/data";
import { stationsAll, stationsArtifact } from "@/data/stations";

// Explorer lazy-loads the map and a cold maplibre-gl transform can take
// seconds; in production a skeleton covers that window by design. findBy's
// own 1s default is the constraint here, so the map waits get a longer one.
// The suite-wide ceiling lives in vite.config.ts.
const MAP_WAIT = { timeout: 20_000 };

async function chooseOption(label: string, option: string) {
  const user = userEvent.setup();

  await user.click(screen.getByRole("combobox", { name: label }));
  await user.click(await screen.findByRole("option", { name: option }));
}

afterEach(() => {
  window.history.replaceState(null, "", window.location.pathname);
});

describe("Explorer", () => {
  it("renders finder, filters, map, and detail panel", async () => {
    render(<Explorer />);

    expect(screen.getByText("Filters")).toBeInTheDocument();
    expect(screen.getByText("Find a station")).toBeInTheDocument();
    expect(screen.getByText("Select a station")).toBeInTheDocument();
    expect(
      await screen.findByLabelText(
        "Interactive map of Mobi stations",
        undefined,
        MAP_WAIT,
      ),
    ).toBeInTheDocument();
  });

  it("selecting a station through the finder updates the detail panel and URL", async () => {
    render(<Explorer />);
    await screen.findByLabelText("Interactive map of Mobi stations", undefined, MAP_WAIT);

    await chooseOption("Find a station", stationsAll[0].name);

    expect(
      screen.getByRole("heading", { name: stationsAll[0].name }),
    ).toBeInTheDocument();
    expect(window.location.search).toContain(`station=${stationsAll[0].id}`);
  });

  it("restores state from the URL", async () => {
    // Use a station that is within 300 m of transit AND has 2019 trips, so the
    // selection is not cleared by the active filter when state is restored.
    const inSlice = stationsArtifact.stations.find(
      (s) => s.nearestTransit.distanceM <= 300 && (s.tripsByYear["2019"] ?? 0) > 0,
    );
    if (!inSlice) throw new Error("No fixture station within 300 m with 2019 trips");
    const station = stationsAll.find((s) => s.id === inSlice.id)!;

    window.history.replaceState(
      null,
      "",
      `?station=${station.id}&year=2019&transit=300`,
    );
    render(<Explorer />);

    expect(
      await screen.findByRole("heading", { name: station.name }),
    ).toBeInTheDocument();
    expect(screen.getByText("Showing 2019 trip volume · station details are trailing 12 months")).toBeInTheDocument();
    expect(
      screen.getByText("within 300 m of rapid transit"),
    ).toBeInTheDocument();
  });

  // Needs a station Mobi has dropped in today's data; skipped, not failed,
  // once every such station has aged off the map or is listed again. Decided
  // from the raw artifact, so an adapter that lost offList fails instead.
  it.skipIf(!stationsArtifact.stations.some((s) => s.offList))(
    "a shared link to a station Mobi dropped opens it with the note",
    async () => {
      const rawId = stationsArtifact.stations.find((s) => s.offList)!.id;
      const dropped = stationsAll.find((s) => s.id === rawId)!;
      window.history.replaceState(null, "", `/?station=${dropped.id}`);
      render(<Explorer />);
      await screen.findByLabelText("Interactive map of Mobi stations", undefined, MAP_WAIT);

      expect(screen.getByRole("heading", { name: dropped.name })).toBeInTheDocument();
      expect(screen.getByText(/^Not on Mobi's station list as of/)).toBeInTheDocument();
      expect(screen.getByText("Off Mobi's current list")).toBeInTheDocument();
      expect(window.location.search).toContain(`station=${dropped.id}`);
    },
  );

  it("changing the year filter updates the scope line and URL", async () => {
    render(<Explorer />);

    await chooseOption("Year", "2021");

    expect(screen.getByText("Showing 2021 trip volume · station details are trailing 12 months")).toBeInTheDocument();
    expect(window.location.search).toContain("year=2021");
  });

  it("reset returns to the trailing window", async () => {
    const user = userEvent.setup();
    render(<Explorer />);

    await chooseOption("Year", "2021");
    await user.click(screen.getByRole("button", { name: "Reset filters" }));

    expect(screen.getByText(/Trailing 12 months to/)).toBeInTheDocument();
  });

  it("out-of-range year in URL falls back to the default", async () => {
    const firstDataYear = Number(meta.sourceWindow.firstMonth.slice(0, 4));

    // Too old — before first data year
    window.history.replaceState(null, "", `?year=${firstDataYear - 1}`);
    const { unmount } = render(<Explorer />);
    expect(screen.getByText(/Trailing 12 months to/)).toBeInTheDocument();
    unmount();

    // Too new — after lastCompleteYear
    window.history.replaceState(null, "", `?year=${lastCompleteYear + 1}`);
    render(<Explorer />);
    expect(screen.getByText(/Trailing 12 months to/)).toBeInTheDocument();
  });

  it("coverage mode round-trips through the URL and swaps the explainer", async () => {
    const user = userEvent.setup();
    render(<Explorer />);

    await user.click(screen.getByRole("button", { name: "Coverage", pressed: false }));
    expect(window.location.search).toContain("color=coverage");
    expect(screen.getByText(/marked by/)).toBeInTheDocument();
    expect(screen.getByText("Mobi access")).toBeInTheDocument();

    const { unmount } = render(<Explorer />);
    expect(screen.getAllByRole("button", { name: "Coverage", pressed: true })).toHaveLength(2);
    unmount();
  });

  it("colorMode round-trips through the URL", async () => {
    const user = userEvent.setup();
    render(<Explorer />);

    // Default: no color param in URL
    expect(window.location.search).not.toContain("color=");

    // Switch to leisure
    await user.click(screen.getByRole("button", { name: "Leisure share", pressed: false }));
    expect(window.location.search).toContain("color=leisure");

    // Reload state from that URL and confirm colorMode restores
    const { unmount } = render(<Explorer />);
    expect(screen.getAllByRole("button", { name: "Leisure share", pressed: true })).toHaveLength(2);
    unmount();

    // Switch back to score — param should disappear
    await user.click(screen.getByRole("button", { name: "Transit score", pressed: false }));
    expect(window.location.search).not.toContain("color=");
  });
});
