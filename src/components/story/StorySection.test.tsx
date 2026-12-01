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
});
