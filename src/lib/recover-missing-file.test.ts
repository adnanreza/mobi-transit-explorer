import { QUIET_MS, scriptsToRefetch, shouldRecover } from "@/lib/recover-missing-file";

describe("recovering from a file that went missing in a deploy", () => {
  it("tries once, then stays quiet so a file that is really gone cannot loop the page", () => {
    const now = 1_000_000;
    expect(shouldRecover(now, null)).toBe(true);
    expect(shouldRecover(now, now - 1)).toBe(false);
    expect(shouldRecover(now, now - QUIET_MS)).toBe(false);
    expect(shouldRecover(now, now - QUIET_MS - 1)).toBe(true);
    // a mangled stored value must not block recovery for good
    expect(shouldRecover(now, Number.NaN)).toBe(true);
  });

  it("refetches the page's own script files and the one the error names, each once", () => {
    const urls = scriptsToRefetch(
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
      "https://example.test/assets/FlowsSection-xyz.js",
    ]);
    expect(scriptsToRefetch([], "something else broke")).toEqual([]);
  });
});
