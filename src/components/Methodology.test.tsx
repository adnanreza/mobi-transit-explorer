import { render, screen } from "@testing-library/react";
import { Methodology } from "@/components/Methodology";
import {
  airquality,
  cannotPlaceSentence,
  crashContext,
  forecast,
  mapCountSentence,
  meta,
  offListSentence,
  sourceSpanLabel,
  uncoveredSentence,
} from "@/data";

describe("Methodology", () => {
  it("renders the case-study sections", () => {
    render(<Methodology />);

    const driftHeading = `${sourceSpanLabel[0].toUpperCase()}${sourceSpanLabel.slice(1)} of drift`;
    for (const heading of [
      "The data",
      "The pipeline",
      "When a new month lands",
      driftHeading,
      "Data quality",
      "Scores and rules",
      "Air quality",
      "Crash context",
      "What this data cannot say",
    ]) {
      expect(screen.getByRole("heading", { name: heading })).toBeInTheDocument();
    }
  });

  it("surfaces generated pipeline numbers, not hand-written ones", () => {
    render(<Methodology />);

    expect(
      screen.getAllByText(new RegExp(meta.quality.rowsLanded.toLocaleString("en-CA"))).length,
    ).toBeGreaterThan(0);
    expect(
      screen.getAllByText(new RegExp(meta.quality.rowsKept.toLocaleString("en-CA"))).length,
    ).toBeGreaterThan(0);
  });

  it("links to the committed data-quality report", () => {
    render(<Methodology />);

    expect(
      screen.getByRole("link", { name: "the data-quality report" }),
    ).toHaveAttribute(
      "href",
      expect.stringContaining("docs/data-quality-report.md"),
    );
  });

  it("keeps the honest limitations", () => {
    render(<Methodology />);

    expect(screen.getByText(/association, not cause/)).toBeInTheDocument();
  });

  it("reproduces both required ICBC licence texts verbatim", () => {
    render(<Methodology />);

    // Licence conditions, not prose: these must appear exactly, including the
    // U+2019 apostrophe, or the site is out of compliance.
    expect(screen.getByText(new RegExp(escapeRegExp(crashContext.licence.attribution)))).toBeInTheDocument();
    expect(screen.getByText(new RegExp(escapeRegExp(crashContext.licence.disclaimer)))).toBeInTheDocument();
  });

  it("reproduces the OGL-BC attribution and derives the air-quality facts", () => {
    render(<Methodology />);

    // Same compliance rule as ICBC: the attribution statement must appear
    // verbatim (the literal string is pinned in generated.test.ts).
    expect(
      screen.getByText(new RegExp(escapeRegExp(airquality.licence.attribution))),
    ).toBeInTheDocument();
    // The threshold and verified-through year render from the artifact, so
    // the next BC ENV vintage updates this paragraph by itself.
    expect(
      screen.getByText(new RegExp(`exceed ${airquality.smokeThresholdUgM3} ug/m3`)),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        new RegExp(`verified\\s+readings through ${airquality.verifiedThrough.slice(0, 4)}`),
      ),
    ).toBeInTheDocument();
  });

  it("names the PM2.5 days no source holds only when there are any (spec 056)", () => {
    // The wording is tested on fixed inputs in generated.test.ts.
    const { container } = render(<Methodology />);
    const text = (container.textContent ?? "").replace(/\s+/g, " ");
    const sentence = uncoveredSentence(airquality.uncovered);
    if (sentence) {
      expect(text).toContain(`are used as published. ${sentence} Every smoke day is compared`);
    } else {
      expect(text).not.toContain("could not be recovered");
      expect(text).toContain("are used as published. Every smoke day is compared");
    }
  });

  it("describes the forecast's inputs, grading rule and dropped days from the artifact", () => {
    const { container } = render(<Methodology />);
    const text = (container.textContent ?? "").replace(/\s+/g, " ");
    const card = forecast.modelCard;
    const ev = card.evaluation;

    // every model input is named (the month takes two of them)
    expect(text).toContain(
      `over ${card.features.length} inputs: day of week, a weekend flag, the month`,
    );
    expect(text).toContain("a year counter, and a BC-holiday flag");
    // the fixed complete-year rule, stated with the artifact's own years
    expect(text).toContain(
      "the last complete year is the one before the year of the data's last month",
    );
    expect(text).toContain(
      `${ev.lastCompleteYear} is the last complete year and ${ev.lastCompleteYear + 1} joins training once the data reaches January ${ev.lastCompleteYear + 2}`,
    );
    expect(text).toContain("Its average miss must be smaller than both over all scored days before it ships.");
    expect(text).toContain("given each day's recorded temperature and rain");
    // the page owns up to the rule having changed, and why
    expect(text).toContain("This rule replaced an earlier one in December 2026.");
    expect(text).toContain("it is not a pass or fail test");
    expect(text).not.toMatch(/seasonal-naive/);
    // days drop for missing temperature OR precipitation, so it says weather
    expect(text).toContain(
      `leaves out ${card.droppedDays.total.toLocaleString("en-CA")} days lacking Environment Canada weather`,
    );
    expect(text).toContain(
      `${card.droppedDays.beforeHoldout} before ${ev.holdoutStart.slice(0, 4)} (${card.droppedDays.perYear["2020"]} of them in 2020)`,
    );
  });

  it("places the station-list sentences, whatever today's counts are", () => {
    // The wording is tested on fixed inputs in generated.test.ts; this only
    // checks the page uses those sentences with the real artifact.
    const { container } = render(<Methodology />);
    const text = (container.textContent ?? "").replace(/\s+/g, " ");

    expect(text).toContain(offListSentence(meta));
    expect(text).toContain(mapCountSentence(meta));
    const cannotPlace = cannotPlaceSentence(meta);
    if (cannotPlace) expect(text).toContain(cannotPlace);
    expect(text).not.toContain("312");
    // The list is not called seasonal on one station's evidence, and a
    // station leaves the map when the data, not the calendar, moves on.
    expect(text).toContain(
      "Mobi's feed lists only the stations it runs today. When Mobi takes a station off " +
        "the list, for a season or for good, its location goes with it.",
    );
    expect(text).toContain("until the data runs 12 months past its last trip");
    expect(text).not.toMatch(/in winter|12 months old/);
  });

  it("renders the crash context section with its radius sensitivity", () => {
    render(<Methodology />);

    expect(screen.getByRole("heading", { name: "Crash context" })).toBeInTheDocument();
    for (const row of crashContext.radiusSensitivity) {
      expect(
        screen.getByText(new RegExp(`${row.radiusM} m matches`)),
      ).toBeInTheDocument();
    }
  });
});

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}
