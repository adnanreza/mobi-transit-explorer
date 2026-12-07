import path from "node:path";
import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";
import { buildImmutableAssetHeaders } from "./src/lib/asset-headers";

// The headline typeface is only discovered once the stylesheet has loaded and
// text has been laid out, which puts it a round trip behind everything else.
// Naming it in the HTML lets the browser fetch it alongside the CSS and JS.
// The file name carries a content hash, so it is looked up in the bundle.
function preloadHeadlineFont(): Plugin {
  return {
    name: "preload-headline-font",
    transformIndexHtml: {
      order: "post",
      handler(_html, ctx) {
        const font = Object.keys(ctx.bundle ?? {}).find((file) =>
          /inter-tight-latin-wght-normal-[\w-]+\.woff2$/.test(file),
        );
        if (!font) return [];
        return [
          {
            tag: "link",
            attrs: { rel: "preload", as: "font", type: "font/woff2", href: `/${font}`, crossorigin: "" },
            injectTo: "head",
          },
        ];
      },
    },
  };
}

function immutableAssetHeaders(): Plugin {
  return {
    name: "immutable-asset-headers",
    apply: "build",
    enforce: "post",
    generateBundle(_options, bundle) {
      this.emitFile({
        type: "asset",
        fileName: "_headers",
        source: buildImmutableAssetHeaders(Object.keys(bundle)),
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), preloadHeadlineFont(), immutableAssetHeaders()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: "./src/test/setup.ts",
    // e2e/ is Playwright's (npm run test:e2e), not Vitest's.
    exclude: ["node_modules/**", "dist/**", "e2e/**"],
    // These are behaviour tests, not performance tests. Several files mount
    // components that pull the whole generated-data layer or lazy-load
    // MapLibre, and on a busy machine a cold worker can spend seconds on the
    // transform alone: the 5s default produced failures that moved from run
    // to run. A generous ceiling keeps a genuine hang failing while removing
    // the flake. Raised in spec 046 after per-test timeouts turned into
    // whack-a-mole across four files.
    testTimeout: 30_000,
    hookTimeout: 30_000,
  },
});
