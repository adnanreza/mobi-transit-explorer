import { render, screen, within } from "@testing-library/react";
import { StorySection } from "@/components/story/StorySection";
import { purposeChapter } from "@/components/story/purposeContent";
import {
  ebikeChapter,
  growthChapter,
  membershipChapter,
  pandemicChapter,
  seasonsChapter,
  smokeChapter,
  weatherChapter,
} from "@/components/story/storyContent";
import { airquality, monthly, weather } from "@/data";
import { stationsArtifact } from "@/data/stations";

const BLUE = "var(--chart-blue)";
const GRAY = "var(--chart-gray)";

const chapters = [
  growthChapter(),
  seasonsChapter(),
  pandemicChapter(),
  ebikeChapter(),
  weatherChapter(),
  smokeChapter(),
  purposeChapter(),
  membershipChapter(),
];

// The purpose chapter loads after the rest (it needs the per-station data),
// so every test waits for it before looking at the whole story.
async function renderStory() {
  render(<StorySection />);
  await screen.findByRole("heading", { name: purposeChapter().headline });
}

describe("StorySection", () => {
  it("renders all chapters with headline, chart, and caption", async () => {
    await renderStory();

    for (const chapter of chapters) {
      expect(
        screen.getByRole("heading", { name: chapter.headline }),
      ).toBeInTheDocument();
      expect(screen.getByText(chapter.caption)).toBeInTheDocument();
    }
  });

  it("marks each chapter as an article", async () => {
    await renderStory();

    expect(screen.getAllByRole("article")).toHaveLength(chapters.length);
  });

  it("each story chart exposes the chapter caption as its accessible name", async () => {
    await renderStory();

    for (const chapter of chapters) {
      // The chart container carries role="img" with aria-label = chapter.caption
      expect(screen.getByRole("img", { name: chapter.caption })).toBeInTheDocument();
    }
  });

  it("draws every chart as real marks, not a placeholder or a canvas", async () => {
    await renderStory();

    // A blank chart was the bug that prompted the SVG rebuild (spec 051): a
    // canvas could lose its pixels and nothing repainted it. These charts are
    // markup, so the test can see what the reader sees.
    expect(document.querySelector("canvas")).toBeNull();
    for (const chapter of chapters) {
      const chart = screen.getByRole("img", { name: chapter.caption });
      const marks = chart.querySelectorAll("svg path[d^='M'], svg rect");
      expect(marks.length, chapter.id).toBeGreaterThan(0);
      // y-axis labels are present, so the axis was laid out from real data
      expect(within(chart).getAllByText(/^[\d,.]+%?$/).length, chapter.id).toBeGreaterThan(1);
    }
  });

  it("puts the emphasis where each caption says it is", async () => {
    await renderStory();
    const chartOf = (caption: string) => screen.getByRole("img", { name: caption });
    const lines = (el: HTMLElement) => [...el.querySelectorAll("svg path[fill='none']")];
    const bars = (el: HTMLElement) => [...el.querySelectorAll("svg rect")];
    const stroke = (el: Element) => el.getAttribute("stroke");
    const fill = (el: Element) => el.getAttribute("fill");

    // Seasons: "the blue line is the last year; the grey lines are every year
    // before it". One blue line, drawn last, on top.
    const seasons = lines(chartOf(seasonsChapter().caption)).map(stroke);
    expect(seasons.filter((s) => s === BLUE)).toHaveLength(1);
    expect(seasons[seasons.length - 1]).toBe(BLUE);
    expect(seasons.slice(0, -1).every((s) => s === GRAY)).toBe(true);

    // Pandemic: the whole record in grey, with June 2019 to June 2022
    // repeated in blue on top of it.
    const [record, stretch] = lines(chartOf(pandemicChapter().caption));
    expect([stroke(record), stroke(stretch)]).toEqual([GRAY, BLUE]);
    const windowMonths = monthly.filter((m) => m.month >= "2019-06" && m.month <= "2022-06").length;
    expect(stretch.getAttribute("d")!.match(/C/g)).toHaveLength(windowMonths - 1);
    expect(record.getAttribute("d")!.match(/C/g)).toHaveLength(monthly.length - 1);

    // Weather: "the blue bar is the busiest band".
    const weatherBars = bars(chartOf(weatherChapter().caption));
    const heights = weatherBars.map((bar) => Number(bar.getAttribute("height")));
    expect(weatherBars).toHaveLength(weather.length);
    expect(weatherBars.map(fill).filter((f) => f === BLUE)).toHaveLength(1);
    expect(fill(weatherBars[heights.indexOf(Math.max(...heights))])).toBe(BLUE);

    // Smoke: "blue bars are smoke days", one bar per day in the window.
    const smokeBars = bars(chartOf(smokeChapter().caption));
    expect(smokeBars.map((bar) => fill(bar) === BLUE)).toEqual(airquality.sept2020.map((d) => d.smoke));

    // Purpose: "blue bars mark the majority-leisure stations", tallest first.
    const purposeBars = bars(chartOf(purposeChapter().caption));
    const majority = stationsArtifact.stations.filter((s) => (s.leisureSharePct ?? -1) >= 50).length;
    expect(purposeBars.map(fill).filter((f) => f === BLUE)).toHaveLength(majority);
    expect(purposeBars.slice(0, majority).every((bar) => fill(bar) === BLUE)).toBe(true);
    const purposeHeights = purposeBars.map((bar) => Number(bar.getAttribute("height")));
    expect([...purposeHeights].sort((a, b) => b - a)).toEqual(purposeHeights);

    // Membership: Corporate is the one blue line, named in the legend.
    const membership = chartOf(membershipChapter().caption);
    expect(lines(membership).map(stroke).filter((s) => s === BLUE)).toHaveLength(1);
    expect(stroke(lines(membership)[0])).toBe(BLUE);
    expect(membership).toHaveTextContent("Corporate");
  });

  it("labels a monthly axis by year, at each January", async () => {
    await renderStory();
    const growth = screen.getByRole("img", { name: growthChapter().caption });
    const years = [...new Set(monthly.filter((m) => m.month.endsWith("-01")).map((m) => m.month.slice(0, 4)))];
    for (const year of years) expect(within(growth).getByText(year)).toBeInTheDocument();
    expect(within(growth).queryByText(monthly[0].month)).toBeNull();
  });
});
