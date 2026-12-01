// The purpose chapter's copy. It lives apart from storyContent.ts because it
// reads the per-station artifact (@/data/stations), which is kept out of the
// bundle the first screen waits on.

import type { EbikeArtifact, StationsArtifact } from "@/data/contracts";
import { ebike } from "@/data";
import { stationsArtifact } from "@/data/stations";
import type { Chapter } from "@/components/story/storyContent";

export function purposeChapter(
  artifact: EbikeArtifact = ebike,
  stations: StationsArtifact = stationsArtifact,
): Chapter {
  const classified = stations.stations.filter((s) => s.leisureSharePct !== null);
  const most = classified.reduce((a, b) =>
    (b.leisureSharePct ?? 0) > (a.leisureSharePct ?? 0) ? b : a,
  );
  const least = classified.reduce((a, b) =>
    (b.leisureSharePct ?? 100) < (a.leisureSharePct ?? 100) ? b : a,
  );
  const { classic, ebike: electric } = artifact.compare;
  return {
    id: "purpose",
    headline: "Two networks in one.",
    caption:
      `By a documented heuristic, about ${Math.round(artifact.purpose.leisureSharePct)}% ` +
      `of the last year's rides are leisure, but they are not evenly spread: ` +
      `${most.name} runs ${Math.round(most.leisureSharePct ?? 0)}% leisure while ` +
      `${least.name} runs ${Math.round(least.leisureSharePct ?? 0)}%. The seawall and the ` +
      `commute share one fleet. E-bikes serve both harder: median trips are longer ` +
      `(${electric.medianDistanceKm} km vs ${classic.medianDistanceKm} km), faster ` +
      `(${electric.medianSpeedKmh} vs ${classic.medianSpeedKmh} km/h), and straighter ` +
      `(detour ${electric.medianDetour}× vs ${classic.medianDetour}×). ` +
      "Blue bars mark the majority-leisure stations.",
  };
}
