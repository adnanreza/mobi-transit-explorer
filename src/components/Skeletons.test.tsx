import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Ghost, MapSkeleton, SectionGhost } from "@/components/Skeletons";

describe("skeletons", () => {
  it("are hidden from assistive tech", () => {
    for (const ui of [<Ghost key="g" />, <MapSkeleton key="m" />, <SectionGhost key="s" />]) {
      const { container, unmount } = render(ui);
      expect(container.firstElementChild).toHaveAttribute("aria-hidden", "true");
      unmount();
    }
  });

  it("hold still: nothing in an outline animates", () => {
    // The page once ran 215 looping pulse animations, most of them off
    // screen (spec 051). An outline is a placeholder, not a spinner.
    const { container } = render(
      <>
        <Ghost />
        <MapSkeleton />
        <SectionGhost />
      </>,
    );
    expect(container.querySelector("[class*='animate-']")).toBeNull();
  });
});
