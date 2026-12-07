import { lazy } from "react";
import { Bike, Database } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { Deferred } from "@/components/Deferred";
import { OverviewCards } from "@/components/OverviewCards";
import { PageSection } from "@/components/PageSection";
import { RealMobiCharts } from "@/components/RealMobiCharts";
import { Reveal } from "@/components/Reveal";
import { StorySection } from "@/components/story/StorySection";
import { SectionHeader } from "@/components/SectionHeader";
import { SectionGhost } from "@/components/Skeletons";
import { Button } from "@/components/ui/button";
import {
  meta,
  sourceSpanLabel,
  sourceSpanYearsTitle,
  sourceYearRange,
  windowLabel,
} from "@/data";

// Below-the-fold sections that carry heavy UI or data dependencies (Radix
// Select + Floating UI in Forecast, per-station and flow JSON in Flows/Map/
// Signals/Requests, and the long Methodology case study) load as separate
// files so the hero does not wait on them (specs 051, 059). They start
// downloading as soon as the page renders and each shows a still outline until
// it arrives. The outlines' heights match each section's measured heights at
// 390 px and 1280 px; widths in between are approximate, and scroll anchoring
// absorbs the difference.
const WeatherModelBlock = lazy(() =>
  import("@/components/story/WeatherModelBlock").then((m) => ({ default: m.WeatherModelBlock })),
);
const FlowsSection = lazy(() =>
  import("@/components/flows/FlowsSection").then((m) => ({ default: m.FlowsSection })),
);
const Explorer = lazy(() => import("@/components/Explorer").then((m) => ({ default: m.Explorer })));
const OpportunityTable = lazy(() =>
  import("@/components/OpportunityTable").then((m) => ({ default: m.OpportunityTable })),
);
const PersonalRequests = lazy(() =>
  import("@/components/PersonalRequests").then((m) => ({ default: m.PersonalRequests })),
);
const Methodology = lazy(() =>
  import("@/components/Methodology").then((m) => ({ default: m.Methodology })),
);

const navItems = [
  { label: "Overview", href: "#overview" },
  { label: sourceSpanYearsTitle, href: "#story" },
  { label: "Forecast", href: "#forecast" },
  { label: "Flows", href: "#flows" },
  { label: "Map", href: "#map" },
  { label: "Signals", href: "#opportunities" },
  { label: "Requests", href: "#requests" },
  { label: "Methodology", href: "#methodology" },
];

const totalTrips = meta.totals.trips.toLocaleString("en-CA");
const millionKm = (meta.totals.distanceKm / 1e6).toFixed(1);

function App() {
  return (
    <AppShell navItems={navItems}>
      <PageSection spacing="hero" className="mx-auto max-w-4xl">
        <p className="eyebrow">
          Mobi bike share · Vancouver · {sourceYearRange}
        </p>
        <h2 className="mt-5 text-[clamp(2.5rem,7vw,6rem)] font-medium leading-[0.95] tracking-[-0.024em] text-foreground">
          {sourceSpanYearsTitle} of Vancouver,
          <br />
          by bike share.
        </h2>
        <p className="mt-8 max-w-2xl text-lg leading-8 text-muted-foreground sm:text-xl sm:leading-9">
          {totalTrips} Mobi trips and {millionKm} million kilometres of riding,
          from every monthly trip file Mobi has published. Cleaned and mapped
          against Vancouver's transit network.
        </p>
        <div className="mt-10 flex flex-wrap items-center gap-8">
          <Button asChild variant="cta" className="group">
            <a href="#map">
              See the map
              <Bike
                aria-hidden="true"
                className="h-4 w-4 transition-transform duration-300 group-hover:translate-x-0.5 motion-reduce:transition-none motion-reduce:group-hover:translate-x-0"
              />
            </a>
          </Button>
          <Button asChild variant="cta" className="group">
            <a href="#methodology">
              How the data works
              <Database
                aria-hidden="true"
                className="h-4 w-4 transition-transform duration-300 group-hover:translate-x-0.5 motion-reduce:transition-none motion-reduce:group-hover:translate-x-0"
              />
            </a>
          </Button>
        </div>
      </PageSection>

      <Reveal>
        <PageSection id="overview" className="space-y-10">
          <SectionHeader
            title="Overview"
            description={`A fast read on ${sourceSpanLabel} of public Mobi trips (${windowLabel}): volume, timing, bike mix, and where the network is busiest.`}
          />
          <OverviewCards />
          <RealMobiCharts />
        </PageSection>
      </Reveal>

      <Reveal>
        <PageSection id="story" className="space-y-14">
          <SectionHeader
            title={sourceSpanYearsTitle}
            description={`What changed between the first full year and today: growth, seasons, a pandemic, and a new kind of bike. Data: ${windowLabel}.`}
          />
          <StorySection />
        </PageSection>
      </Reveal>

      <Reveal>
        <PageSection id="forecast" className="space-y-10">
          <SectionHeader
            title="Forecast"
            description="What moves ridership: a model over the calendar and Environment Canada weather, graded each year on days it never saw. Pick a day."
          />
          <Deferred what="the forecast widget" fallback={<SectionGhost className="min-h-[66rem] xl:min-h-[34rem]" />}>
            <WeatherModelBlock />
          </Deferred>
        </PageSection>
      </Reveal>

      <Reveal>
        <PageSection id="flows" className="space-y-10">
          <SectionHeader
            title="Flows"
            description="Bikes don't stay where riders leave them. Where the network fills, where it drains, and the daily work of putting it back."
          />
          <Deferred what="the flows section" fallback={<SectionGhost className="min-h-[101rem] xl:min-h-[73rem]" />}>
            <FlowsSection />
          </Deferred>
        </PageSection>
      </Reveal>

      <Reveal>
        <PageSection id="map" className="space-y-10">
          <SectionHeader
            title="Map"
            description="Every station with trips in the last 12 months. Open circles are stations Mobi has since dropped, shown where it last listed them. Explore trailing-12-month metrics and each station's transit connector profile."
          />
          <Deferred what="the map section" fallback={<SectionGhost className="min-h-[82rem] xl:min-h-[42rem]" />}>
            <Explorer />
          </Deferred>
        </PageSection>
      </Reveal>

      <Reveal>
        <PageSection id="opportunities" className="space-y-10">
          <SectionHeader
            title="Signals to validate"
            description="Where the data shows pressure or unrealized transit connections. Patterns worth investigating, ranked from the trailing twelve months of trips."
          />
          <Deferred what="the signals table" fallback={<SectionGhost className="min-h-[112rem] xl:min-h-[46rem]" />}>
            <OpportunityTable />
          </Deferred>
        </PageSection>
      </Reveal>

      <Reveal>
        <PageSection id="requests" className="space-y-10">
          <SectionHeader
            title="Personal requests"
            description="Everything above is what the data says. This is what a rider asks: four requests from someone whose commute falls off the bottom edge of the map."
          />
          <Deferred what="the requests section" fallback={<SectionGhost className="min-h-[103rem] xl:min-h-[60rem]" />}>
            <PersonalRequests />
          </Deferred>
        </PageSection>
      </Reveal>

      <Reveal>
        <PageSection id="methodology" className="space-y-10">
          <SectionHeader
            title="Methodology"
            description={`How ${sourceSpanLabel} of messy public files (${windowLabel}) become one dataset, what the connector score means, and what the data cannot say.`}
          />
          <Deferred what="the methodology section" fallback={<SectionGhost className="min-h-[682rem] xl:min-h-[340rem]" />}>
            <Methodology />
          </Deferred>
        </PageSection>
      </Reveal>
    </AppShell>
  );
}

export default App;
