import { fireEvent, render, screen } from "@testing-library/react";
import { RealMobiCharts } from "@/components/RealMobiCharts";
import { hourly, lastCompleteYear } from "@/data";
import { stationsArtifact } from "@/data/stations";

function weekdaysIn(year: number): { weekdays: number; weekendDays: number } {
  let weekdays = 0;
  let weekendDays = 0;
  for (const date = new Date(Date.UTC(year, 0, 1)); date.getUTCFullYear() === year; date.setUTCDate(date.getUTCDate() + 1)) {
    if (date.getUTCDay() === 0 || date.getUTCDay() === 6) weekendDays += 1;
    else weekdays += 1;
  }
  return { weekdays, weekendDays };
}

describe("RealMobiCharts", () => {
  it("charts departures per day of each type, not yearly totals", () => {
    const { container } = render(<RealMobiCharts />);
    const row = hourly.find((r) => r.year === lastCompleteYear)!;
    const { weekdays, weekendDays } = weekdaysIn(lastCompleteYear);
    const surface = container.querySelector("[style*='touch-action']")!;
    surface.getBoundingClientRect = () =>
      ({ left: 0, top: 0, width: 230, height: 100, right: 230, bottom: 100, x: 0, y: 0, toJSON: () => ({}) }) as DOMRect;
    // 24 points across 230 px: x = 170 is hour 17, the weekday evening peak
    fireEvent.pointerMove(surface, { clientX: 170, pointerType: "mouse" });
    const tip = screen.getByRole("status");
    expect(tip).toHaveTextContent("17:00");
    expect(tip).toHaveTextContent(`Weekday: ${Math.round(row.weekday[17] / weekdays).toLocaleString("en-CA")}`);
    expect(tip).toHaveTextContent(`Weekend day: ${Math.round(row.weekend[17] / weekendDays).toLocaleString("en-CA")}`);
  });

  it("ranks the eight busiest stations, leader first and in blue", async () => {
    const { container } = render(<RealMobiCharts />);
    const top = stationsArtifact.stations.slice(0, 8);
    await screen.findByText(top[0].name);
    const bars = [...container.querySelectorAll<HTMLElement>("[data-bar]")];
    expect(bars).toHaveLength(8);
    expect(bars[0].style.background).toBe("var(--chart-blue)");
    expect(bars.slice(1).every((bar) => bar.style.background === "var(--chart-gray)")).toBe(true);
    const widths = bars.map((bar) => Number.parseFloat(bar.style.width));
    expect([...widths].sort((a, b) => b - a)).toEqual(widths);
    for (const station of top) expect(screen.getByText(station.name)).toBeInTheDocument();
  });
});
