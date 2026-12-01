import { act, render, screen } from "@testing-library/react";
import { afterEach, vi } from "vitest";
import { Deferred } from "@/components/Deferred";
import { Reveal } from "@/components/Reveal";

// The rule these tests pin (spec 039's lesson, kept through spec 051):
// animation never gates content. A section is only ever hidden when it starts
// below the screen AND an observer is in place to bring it back.

const realIO = globalThis.IntersectionObserver;
const realRect = Element.prototype.getBoundingClientRect;

afterEach(() => {
  globalThis.IntersectionObserver = realIO;
  Element.prototype.getBoundingClientRect = realRect;
  vi.restoreAllMocks();
});

function placeAt(top: number) {
  Element.prototype.getBoundingClientRect = () =>
    ({ top, left: 0, width: 100, height: 100, right: 100, bottom: top + 100, x: 0, y: top, toJSON: () => ({}) }) as DOMRect;
}

describe("Reveal", () => {
  it("shows content that is already on screen, with no hidden state at all", () => {
    placeAt(100);
    render(<Reveal>on screen</Reveal>);
    expect(screen.getByText("on screen")).toHaveAttribute("data-reveal", "shown");
  });

  it("hides a section that starts below the screen, then shows it when it arrives", () => {
    let fire: (entries: Partial<IntersectionObserverEntry>[]) => void = () => {};
    globalThis.IntersectionObserver = class {
      constructor(callback: IntersectionObserverCallback) {
        fire = (entries) => callback(entries as IntersectionObserverEntry[], this as unknown as IntersectionObserver);
      }
      observe() {}
      unobserve() {}
      disconnect() {}
      takeRecords() {
        return [];
      }
    } as unknown as typeof IntersectionObserver;
    placeAt(5000);
    render(<Reveal>below</Reveal>);
    const section = screen.getByText("below");
    expect(section).toHaveAttribute("data-reveal", "pending");
    act(() => fire([{ isIntersecting: false }]));
    expect(section).toHaveAttribute("data-reveal", "pending");
    act(() => fire([{ isIntersecting: true }]));
    expect(section).toHaveAttribute("data-reveal", "shown");
  });

  it("reveals when the arrival is not the first entry in the callback", () => {
    // An observer can deliver "off, then on" together. Reading only the first
    // entry would leave the section invisible while it is on screen.
    let fire: (entries: Partial<IntersectionObserverEntry>[]) => void = () => {};
    globalThis.IntersectionObserver = class {
      constructor(callback: IntersectionObserverCallback) {
        fire = (entries) => callback(entries as IntersectionObserverEntry[], this as unknown as IntersectionObserver);
      }
      observe() {}
      unobserve() {}
      disconnect() {}
      takeRecords() {
        return [];
      }
    } as unknown as typeof IntersectionObserver;
    placeAt(5000);
    render(<Reveal>batched</Reveal>);
    act(() => fire([{ isIntersecting: false }, { isIntersecting: true }]));
    expect(screen.getByText("batched")).toHaveAttribute("data-reveal", "shown");
  });

  it("never hides anything for a reader who asked for reduced motion", () => {
    vi.spyOn(window, "matchMedia").mockImplementation(
      (query: string) => ({ matches: query.includes("reduce"), media: query }) as MediaQueryList,
    );
    placeAt(5000);
    render(<Reveal>calm</Reveal>);
    expect(screen.getByText("calm")).toHaveAttribute("data-reveal", "shown");
  });

  it("never hides anything where there is no observer to bring it back", () => {
    // @ts-expect-error simulate a browser without IntersectionObserver
    delete globalThis.IntersectionObserver;
    placeAt(5000);
    render(<Reveal>old browser</Reveal>);
    expect(screen.getByText("old browser")).toHaveAttribute("data-reveal", "shown");
  });
});

describe("Deferred", () => {
  it("replaces a part that fails to load with a sentence, leaving the rest of the page up", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const Broken = () => {
      throw new Error("chunk failed to load");
    };
    render(
      <>
        <p>still here</p>
        <Deferred what="the flows section" fallback={<span>loading</span>}>
          <Broken />
        </Deferred>
      </>,
    );
    expect(screen.getByText("still here")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Could not load the flows section.");
  });
});
