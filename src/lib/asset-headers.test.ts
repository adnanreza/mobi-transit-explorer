import { describe, expect, it } from "vitest";
import { buildImmutableAssetHeaders, CLOUDFLARE_MAX_HEADER_RULES } from "@/lib/asset-headers";

describe("buildImmutableAssetHeaders", () => {
  it("emits sorted exact-path immutable rules for hashed assets only", () => {
    const out = buildImmutableAssetHeaders([
      "index.html",
      "404.html",
      "og-image.png",
      "assets/index-Abc123.js.map",
      "assets/stations-Def456.js",
      "assets/index-Abc123.js",
      "assets/index-Abc123.js",
      "assets/inter-tight-latin-wght-normal-Xyz789.woff2",
    ]);

    const ruleLines = out
      .split("\n")
      .filter((line) => line.trim() !== "" && !line.trim().startsWith("#"));
    const paths = ruleLines.filter((line) => line.startsWith("/"));

    expect(paths.some((p) => p.includes("*"))).toBe(false);
    expect(out).not.toContain("index.html");
    expect(out).not.toContain("404.html");
    expect(out).not.toContain("og-image.png");
    expect(out).not.toContain(".map");

    expect(paths).toEqual([
      "/assets/index-Abc123.js",
      "/assets/inter-tight-latin-wght-normal-Xyz789.woff2",
      "/assets/stations-Def456.js",
    ]);
    expect(out).toContain(
      "/assets/index-Abc123.js\n  Cache-Control: public, max-age=31536000, immutable",
    );
  });

  it("refuses to exceed Cloudflare Pages' 100-rule _headers limit", () => {
    const tooMany = Array.from(
      { length: CLOUDFLARE_MAX_HEADER_RULES + 1 },
      (_, i) => `assets/chunk-${String(i).padStart(3, "0")}-abc.js`,
    );
    expect(() => buildImmutableAssetHeaders(tooMany)).toThrow(/exceeding Cloudflare Pages/);
  });
});
