import { Component, type ReactNode } from "react";

/** Catches an error thrown while a chart draws and shows a sentence in the
 *  chart's place. The charts draw with the page, so without this one bad
 *  value in one chart would unmount everything around it. */
export class ChartBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (this.state.failed) {
      return (
        <div className="flex h-full w-full items-center justify-center rounded-lg border border-dashed border-border text-sm text-muted-foreground">
          This chart could not be drawn.
        </div>
      );
    }
    return this.props.children;
  }
}
