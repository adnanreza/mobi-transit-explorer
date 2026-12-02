import { render } from "@testing-library/react";
import { vi } from "vitest";
import { Methodology } from "@/components/Methodology";

// Two ranges of PM2.5 days no source holds, so the sentence is tested on the
// page without waiting for the archive to drop a year (spec 056 review).
vi.mock("@/data", async (importOriginal) => {
  const mod = await importOriginal<typeof import("@/data")>();
  return {
    ...mod,
    airquality: {
      ...mod.airquality,
      uncovered: [
        { from: "2026-12-21", to: "2026-12-31" },
        { from: "2027-03-04", to: "2027-03-04" },
      ],
    },
  };
});

describe("Methodology when some PM2.5 days could not be recovered", () => {
  it("names them right after the sentence about unverified readings", () => {
    const { container } = render(<Methodology />);
    const text = (container.textContent ?? "").replace(/\s+/g, " ");

    expect(text).toContain(
      "are used as published. Readings for December 21 to December 31, 2026; and March 4, 2027 " +
        "could not be recovered from any of the province's files, so those days are left out. " +
        "Every smoke day is compared",
    );
  });
});
