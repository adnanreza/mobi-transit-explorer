// Station-level hourly flow and rebalancing data (~108 KB JSON). Kept in its
// own module so only FlowsSection downloads and parses it, instead of riding
// along in the stations chunk (spec 059).

import type { FlowsArtifact } from "@/data/contracts";
import flowsJson from "@/data/generated/flows.json";

export const flows = flowsJson as FlowsArtifact;
