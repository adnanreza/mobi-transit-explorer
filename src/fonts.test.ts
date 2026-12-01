/// <reference types="node" />
import { readFileSync } from "node:fs";
import indexHtml from "../index.html?raw";

// The page loads only the letters it draws (src/fonts.css). This test reads
// every string the site can show and fails if one uses a letter that neither
// font file covers, so a new station name cannot quietly fall back to the
// system font. The fix is in src/assets/fonts/README.md.

function parseRanges(css: string): Set<number> {
  const out = new Set<number>();
  for (const part of css.split(",")) {
    const [from, to] = part.trim().replace(/^U\+/i, "").split("-");
    if (!from) continue;
    const start = Number.parseInt(from, 16);
    const end = to ? Number.parseInt(to, 16) : start;
    for (let cp = start; cp <= end; cp += 1) out.add(cp);
  }
  return out;
}

// Read from disk: the test runner replaces stylesheet imports with an empty
// string, even with ?raw.
const fontsCss = readFileSync("src/fonts.css", "utf8");
const interFaces = [...fontsCss.matchAll(/@font-face\s*{[^}]*}/g)]
  .map((m) => m[0])
  .filter((face) => face.includes('"Inter Tight Variable"'));
const covered = new Set<number>();
for (const face of interFaces) {
  const range = /unicode-range:\s*([^;]+);/.exec(face);
  if (range) for (const cp of parseRanges(range[1])) covered.add(cp);
}

// Characters neither typeface contains at all. They have always drawn in the
// system font; listing them keeps the test about new letters only.
const NOT_IN_TYPEFACE = new Set(["̓", "≈", "≤", "≥", "◉", "●"].map((c) => c.codePointAt(0)!));

// Every source and data file the site is built from, as text. Tests are left
// out: their fixtures are not shown to anyone.
const sources: Record<string, string> = {
  ...(import.meta.glob(["./**/*.{ts,tsx,json}", "!./**/*.test.*"], {
    query: "?raw",
    import: "default",
    eager: true,
  }) as Record<string, string>),
  "index.html": indexHtml,
};

describe("font coverage", () => {
  it("declares exactly two Inter Tight files: basic Latin and the names cut", () => {
    expect(interFaces).toHaveLength(2);
    expect(fontsCss).not.toContain("latin-ext");
  });

  it("covers every letter the data and the copy use", () => {
    const missing = new Map<string, string>();
    expect(Object.keys(sources).length).toBeGreaterThan(50);
    for (const [file, text] of Object.entries(sources)) {
      for (const char of text) {
        const cp = char.codePointAt(0)!;
        if (!covered.has(cp) && !NOT_IN_TYPEFACE.has(cp)) {
          missing.set(`U+${cp.toString(16).toUpperCase().padStart(4, "0")} ${char}`, file);
        }
      }
    }
    expect([...missing].map(([char, file]) => `${char} (${file})`)).toEqual([]);
  });

  it("the names cut lists the six letters the station names need", () => {
    const names = interFaces.find((face) => face.includes("inter-tight-names"))!;
    const range = parseRanges(/unicode-range:\s*([^;]+);/.exec(names)![1]);
    expect([...range].map((cp) => String.fromCodePoint(cp)).join("")).toBe("šƛəɬʷḵ");
  });
});
