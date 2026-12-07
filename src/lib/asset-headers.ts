// Exact-path Cloudflare Pages `_headers` generator for Vite's hashed assets
// (spec 059). Every file Vite emits under `assets/` carries a content hash in
// its filename and is safe to cache for a year.
//
// Deliberately never emits a wildcard (`/assets/*` or `:placeholder`): on
// Cloudflare Pages a wildcard rule also matches 404 answers for missing files
// mid-deploy, which would cache a missing chunk for a year and recreate spec
// 055's bug. Exact paths match only files that exist in this deployment's
// `dist/`.

export const CLOUDFLARE_MAX_HEADER_RULES = 100;
export const IMMUTABLE_CACHE_CONTROL = "Cache-Control: public, max-age=31536000, immutable";

const EXACT_ASSET_PATH = /^assets\/[^*:\s#?]+$/;

export function buildImmutableAssetHeaders(bundleFiles: Iterable<string>): string {
  const assets = [...new Set(bundleFiles)]
    .filter((file) => EXACT_ASSET_PATH.test(file) && !file.endsWith(".map"))
    .sort();

  if (assets.length === 0) {
    throw new Error("Expected at least one emitted file under assets/ when generating _headers.");
  }

  if (assets.length > CLOUDFLARE_MAX_HEADER_RULES) {
    throw new Error(
      `Generated ${assets.length} _headers rules, exceeding Cloudflare Pages' limit of ${CLOUDFLARE_MAX_HEADER_RULES}.`,
    );
  }

  const lines = [
    "# Exact-path cache rules for Vite's content-hashed assets (spec 059).",
    "# Never uses wildcards or placeholders so 404s for missing files stay uncached (spec 055).",
    "",
  ];
  for (const file of assets) {
    lines.push(`/${file}`, `  ${IMMUTABLE_CACHE_CONTROL}`, "");
  }
  return lines.join("\n");
}
