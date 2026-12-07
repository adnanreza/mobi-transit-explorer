import { describe, expect, it } from "vitest";
import {
  buildImmutableAssetHeaders,
  CLOUDFLARE_MAX_HEADER_RULES,
  IMMUTABLE_CACHE_CONTROL,
} from "@/lib/asset-headers";

describe("buildImmutableAssetHeaders", () => {
  it("emits sorted exact-path immutable rules and excludes non-assets, maps, wildcards, and placeholders", () => {
    const out = buildImmutableAssetHeaders([
      "index.html",
      "404.html",
      "og-image.png",
      "assets/*",
      "assets/:slug.js",
      "assets/chunk#bad.js",
      "assets/chunk?bad.js",
      "assets/index-Abc123.js.map",
      "assets/stations-Def456.js",
      "assets/index-Abc123.js",
      "assets/index-Abc123.js",
      "assets/inter-tight-latin-wght-normal-Xyz789.woff2",
    ]);

    const ruleLines = out
      .split("\n")
      .filter((line) => line !== "" && !line.startsWith("#"));

    expect(ruleLines).toEqual([
      "/assets/index-Abc123.js",
      `  ${IMMUTABLE_CACHE_CONTROL}`,
      "/assets/inter-tight-latin-wght-normal-Xyz789.woff2",
      `  ${IMMUTABLE_CACHE_CONTROL}`,
      "/assets/stations-Def456.js",
      `  ${IMMUTABLE_CACHE_CONTROL}`,
    ]);
  });

  it("throws when no assets are emitted", () => {
    expect(() => buildImmutableAssetHeaders(["index.html", "404.html"])).toThrow(
      /at least one emitted file/,
    );
  });

  it("allows 100 rules and throws on 101 (Cloudflare Pages limit)", () => {
    const atLimit = Array.from(
      { length: CLOUDFLARE_MAX_HEADER_RULES },
      (_, i) => `assets/chunk-${String(i).padStart(3, "0")}-abc.js`,
    );
    expect(() => buildImmutableAssetHeaders(atLimit)).not.toThrow();

    const overLimit = [...atLimit, "assets/chunk-100-abc.js"];
    expect(() => buildImmutableAssetHeaders(overLimit)).toThrow(/exceeding Cloudflare Pages/);
  });
});
