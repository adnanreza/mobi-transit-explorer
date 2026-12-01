import { RankBars } from "@/components/charts/RankBars";
import { ChartBlock } from "@/components/RealMobiCharts";
import { stationsArtifact } from "@/data/stations";

const rows = stationsArtifact.stations.slice(0, 8).map((station, index) => ({
  label: station.name,
  value: station.trailing12.trips,
  tone: index === 0 ? ("blue" as const) : ("gray" as const),
}));

export default function BusiestStations() {
  return (
    <ChartBlock
      title="Busiest stations, trailing 12 months"
      caption={`${rows[0]?.label ?? ""} leads the network. The seawall, not the office towers, drives peak demand.`}
    >
      <RankBars rows={rows} valueLabel="Departures" />
    </ChartBlock>
  );
}
