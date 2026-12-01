// The heavy half of the app data: the per-station artifact (about 230 KB of
// JSON), the flows artifact (about 110 KB) and every shape derived from them.
// Only sections below the first screen import this module, and App loads
// those sections lazily, so none of it is in the bundle the hero waits on.

import type {
  FlowsArtifact,
  GeneratedOpportunity,
  GeneratedStation,
  StationsArtifact,
  TransitStation,
} from "@/data/contracts";
import type {
  MobiStation,
  Opportunity,
  OpportunityType,
  PriorityLevel,
  StationLabel,
  TransitNode,
} from "@/types";
import stationsJson from "@/data/generated/stations.json";
import flowsJson from "@/data/generated/flows.json";
import { generatedOpportunities, lastCompleteYear } from "@/data";

export const stationsArtifact = stationsJson as StationsArtifact;
export const flows = flowsJson as FlowsArtifact;

// Station x/y use the shared real-geometry projection (viewBox units) so
// every map layer stays geographically consistent.
import { project } from "@/lib/projection";

function slug(name: string): string {
  return name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/(^-|-$)/g, "");
}

// --- transit coverage: nearest Mobi dock per rapid-transit station.
// Drives the map's Coverage view and the Personal Requests annotation; the
// split in the data is stark (every station is either ≤~210 m from a dock or
// ≥1 km), so a 500 m walking threshold is uncontroversial.

export const DOCKED_TRANSIT_RADIUS_M = 500;

function haversineM(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const R = 6371000;
  const p1 = (lat1 * Math.PI) / 180;
  const p2 = (lat2 * Math.PI) / 180;
  const dp = ((lat2 - lat1) * Math.PI) / 180;
  const dl = ((lon2 - lon1) * Math.PI) / 180;
  const a =
    Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(a));
}

export type TransitCoverageRow = {
  name: string;
  line: string;
  nearestDockM: number;
};

/** Nearest dock to each rapid-transit station, farthest first. Only docks
 * Mobi lists today count: a station Mobi has dropped stays on the map while
 * its trips are recent (spec 054), but nobody can take a bike from it.
 * Exported for its fixture tests. */
export function computeTransitCoverage(
  transit: TransitStation[],
  docks: GeneratedStation[],
): TransitCoverageRow[] {
  const listed = docks.filter((s) => !s.offList);
  const seen = new Set<string>();
  const rows: TransitCoverageRow[] = [];
  for (const t of transit) {
    if (seen.has(t.name)) continue;
    seen.add(t.name);
    let best = Infinity;
    for (const s of listed) {
      const d = haversineM(t.lat, t.lon, s.lat, s.lon);
      if (d < best) best = d;
    }
    rows.push({ name: t.name, line: t.line, nearestDockM: Math.round(best) });
  }
  return rows.sort((a, b) => b.nearestDockM - a.nearestDockM);
}

export const transitCoverage: TransitCoverageRow[] = computeTransitCoverage(
  stationsArtifact.transit,
  stationsArtifact.stations,
);

/** Names of the southernmost docks Mobi lists today, southernmost first. A
 * dropped station is not a dock today, wherever it sits. */
export function southernmostDocks(docks: GeneratedStation[], count = 2): string[] {
  return docks
    .filter((s) => !s.offList)
    .sort((a, b) => a.lat - b.lat)
    .slice(0, count)
    .map((s) => s.name);
}

// --- transit nodes

export const transitNodes: TransitNode[] = stationsArtifact.transit.map((t) => ({
  id: slug(t.name),
  name: t.name,
  mode: t.line === "Canada Line" ? "Canada Line" : "SkyTrain",
  area: t.area ?? "",
  ...project(t.lat, t.lon),
  dailyBoardings: 0, // no public per-station boarding feed; not displayed
}));

// --- station adapter

function stationLabel(s: GeneratedStation): StationLabel {
  const ebike = s.trailing12.ebikeSharePct ?? 0;
  if (s.connector.score >= 80) return "Strong connector";
  if (s.nearestTransit.distanceM <= 300 && s.connector.score < 70)
    return "Underused near transit";
  if (s.trailing12.commuteSharePct >= 30 && ebike <= 30) return "E-bike opportunity";
  if (s.trailing12.weekendSharePct >= 50) return "Recreation-heavy";
  return "Expansion opportunity";
}

function completeYearTrend(s: GeneratedStation): number[] {
  const complete = Object.entries(s.tripsByYear)
    .filter(([year]) => Number(year) <= lastCompleteYear)
    .sort(([a], [b]) => Number(a) - Number(b))
    .map(([, trips]) => trips);
  if (complete.length > 0) return complete;
  // A station born in the current year has no complete years yet (first hit:
  // Callister Park - Fan Fest, opened June 2026). Fall back to the partial
  // year so the trend is never empty; the panel hides charts under 2 points.
  return Object.values(s.tripsByYear);
}

const tripCounts = stationsArtifact.stations
  .map((s) => s.trailing12.trips)
  .sort((a, b) => a - b);
const tercile = (q: number) => tripCounts[Math.floor(q * (tripCounts.length - 1))];
const [volumeT1, volumeT2] = [tercile(1 / 3), tercile(2 / 3)];

function toMobiStation(s: GeneratedStation): MobiStation {
  const ebikeShare = Math.round(s.trailing12.ebikeSharePct ?? 0);
  return {
    id: s.id,
    name: s.name,
    sourceStationName: s.fullName,
    area: `${s.nearestTransit.distanceM.toLocaleString("en-CA")} m to ${s.nearestTransit.name}`,
    ...project(s.lat, s.lon),
    nearbyTransitNode: slug(s.nearestTransit.name),
    connectorScore: s.connector.score,
    monthlyTrips: Math.round(s.trailing12.trips / 12),
    trailing12Trips: s.trailing12.trips,
    ...(s.offList ? { offList: s.offList } : {}),
    // proximity index from real distance (0-100); panel copy is revised in 022
    tripsNearTransitPercentage: s.connector.components.transitProximity,
    ebikeShare,
    label: stationLabel(s),
    topDestinations: s.trailing12.topDestinations.slice(0, 3).map((d) => d.name),
    tripVolume:
      s.trailing12.trips >= volumeT2 ? "High" : s.trailing12.trips >= volumeT1 ? "Medium" : "Low",
    commuteStrength:
      s.trailing12.commuteSharePct >= 35
        ? "High"
        : s.trailing12.commuteSharePct >= 22
          ? "Medium"
          : "Low",
    bikeTypeSplit: { classic: 100 - ebikeShare, ebike: ebikeShare },
    trend: completeYearTrend(s),
    connectorScoreComponents: {
      transitProximity: s.connector.components.transitProximity,
      tripVolume: s.connector.components.tripVolume,
      commutePattern: s.connector.components.commutePattern,
      ebikeShare: s.connector.components.ebikeShare,
      stationConnectivity: s.connector.components.destinationDiversity,
    },
  };
}

export const stationsAll: MobiStation[] = stationsArtifact.stations.map(toMobiStation);

// Convenience slice of the busiest stations (kept for chart-style consumers).
export const stations: MobiStation[] = stationsAll.slice(0, 40);

// --- opportunities adapter

const stationById = new Map(stationsAll.map((s) => [s.id, s]));

function opportunityReason(o: GeneratedOpportunity): string {
  const e = o.evidence;
  switch (o.rule) {
    case "dock-capacity-pressure":
      return `${e.tripsPerDockDay} departures per dock per day over the last 12 months vs a network median of ${e.networkMedian}. That is ${Number(e.trips).toLocaleString("en-CA")} trips across ${e.capacity} docks.`;
    case "ebike-gap":
      return `Commute share of ${e.commuteSharePct}% is in the network's top quartile, but e-bike share is only ${e.ebikeSharePct}% (bottom quartile is ${e.ebikeP25}%).`;
    case "transit-connector-gap":
      return `${e.nearestTransitM} m from ${e.nearestTransit} with ${Number(e.trips).toLocaleString("en-CA")} trips in 12 months, yet a connector score of ${e.connectorScore}.`;
    case "seasonal-underuse":
      return `${e.weekendSharePct}% of ${Number(e.trips).toLocaleString("en-CA")} trips happen on weekends: leisure-pattern demand worth monitoring for seasonality.`;
  }
}

export const opportunities: Opportunity[] = generatedOpportunities.map((o) => ({
  rank: o.rank,
  stationId: o.stationId,
  area: stationById.get(o.stationId)?.area ?? o.stationName,
  type: o.type as OpportunityType,
  reason: opportunityReason(o),
  priority: o.priority as PriorityLevel,
}));
