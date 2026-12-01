import {
  QUIET_MS,
  YOUNG_PAGE_MS,
  filesToRefetch,
  mayReload,
  shouldRecover,
} from "@/lib/recover-missing-file";

describe("recovering from a file that went missing in a deploy", () => {
  it("reloads once, then stays quiet so a file that is really gone cannot loop the page", () => {
    const now = 1_000_000;
    expect(shouldRecover(now, null)).toBe(true);
    expect(shouldRecover(now, now - 1)).toBe(false);
    expect(shouldRecover(now, now - QUIET_MS)).toBe(false);
    expect(shouldRecover(now, now - QUIET_MS - 1)).toBe(true);
    // a mangled stored value must not block recovery for good
    expect(shouldRecover(now, Number.NaN)).toBe(true);
  });

  it("never reloads a page the reader has been on for a while", () => {
    // A file failing at page load is retried for free. The map's file failing
    // minutes later would throw the reader back to the top of the page.
    const now = 1_000_000;
    expect(mayReload(now, null, 800)).toBe(true);
    expect(mayReload(now, null, YOUNG_PAGE_MS)).toBe(true);
    expect(mayReload(now, null, YOUNG_PAGE_MS + 1)).toBe(false);
    expect(mayReload(now, null, 5 * 60_000)).toBe(false);
    // young, but it reloaded a moment ago
    expect(mayReload(now, now - 2_000, 800)).toBe(false);
  });

  it("refetches the page's own script and style files and the one the error names, each once", () => {
    const urls = filesToRefetch(
      [
        "https://example.test/assets/index-abc.js",
        "https://example.test/assets/stations-def.js",
        "https://example.test/assets/index-abc.js",
        "https://example.test/assets/index-abc.css",
        "https://example.test/assets/font.woff2",
        "https://other.test/tiles/0-255.pbf",
        "https://example.test/beacon.min.js",
      ],
      "Failed to fetch dynamically imported module: https://example.test/assets/FlowsSection-xyz.js",
    );
    expect(urls).toEqual([
      "https://example.test/assets/index-abc.js",
      "https://example.test/assets/stations-def.js",
      "https://example.test/assets/index-abc.css",
      "https://example.test/assets/FlowsSection-xyz.js",
    ]);
    // a stylesheet named by the error (the map's) is refetched too
    expect(
      filesToRefetch([], "Unable to preload CSS for https://example.test/assets/InteractiveMap-q.css"),
    ).toEqual(["https://example.test/assets/InteractiveMap-q.css"]);
    // WebKit's messages name no file; the resource list still covers it
    expect(filesToRefetch(["https://example.test/assets/a.js"], "Importing a module script failed.")).toEqual([
      "https://example.test/assets/a.js",
    ]);
    expect(filesToRefetch([], "something else broke")).toEqual([]);
  });
});
