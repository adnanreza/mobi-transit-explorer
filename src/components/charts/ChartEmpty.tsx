/** What a chart shows when its data is empty: a sentence, never a bare axis
 *  or a blank box that reads as a chart that failed to load. */
export function ChartEmpty() {
  return (
    <div className="flex h-full w-full items-center justify-center rounded-lg border border-dashed border-border text-sm text-muted-foreground">
      No data to chart here yet.
    </div>
  );
}
