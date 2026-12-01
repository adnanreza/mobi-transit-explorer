import type { ReactNode } from "react";
import { ChartBoundary } from "@/components/charts/ChartBoundary";
import { Ghost } from "@/components/Skeletons";

type ChapterArticleProps = {
  id: string;
  headline: string;
  caption: string;
  /** The chapter's chart. */
  children: ReactNode;
};

/** One story chapter: a headline claim, the chart behind it, and the caption
 *  that reads the chart out. The caption doubles as the chart's accessible
 *  name. */
export function ChapterArticle({ id, headline, caption, children }: ChapterArticleProps) {
  return (
    <article aria-labelledby={`story-${id}`}>
      <h3
        id={`story-${id}`}
        className="max-w-3xl text-3xl font-medium leading-tight tracking-[-0.02em] text-foreground sm:text-5xl"
      >
        {headline}
      </h3>
      <div className="mt-10 h-64 min-w-0 sm:h-80" role="img" aria-label={caption}>
        <ChartBoundary>{children}</ChartBoundary>
      </div>
      <p className="mt-6 max-w-2xl text-base leading-7 text-muted-foreground">{caption}</p>
    </article>
  );
}

/** The outline of a chapter that is still loading. It holds the chapter's
 *  anchor and about its height (within some 70 px on a wide screen, 210 px
 *  on a phone), so the page below moves little when the real chapter arrives. */
export function ChapterGhost({ id }: { id: string }) {
  return (
    <div id={`story-${id}`} aria-hidden="true">
      <Ghost className="h-9 w-2/3 sm:h-12" />
      <Ghost className="mt-10 h-64 w-full sm:h-80" />
      <Ghost className="mt-6 h-4 w-full max-w-2xl" />
      <Ghost className="mt-3 h-4 w-5/6 max-w-xl" />
      <Ghost className="mt-3 h-4 w-2/3 max-w-lg" />
    </div>
  );
}
