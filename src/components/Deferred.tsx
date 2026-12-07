import { Component, Suspense, type ReactNode } from "react";

// Below-the-fold parts of the page that carry heavier UI or data modules
// (Forecast, Methodology, and the station/flow sections) arrive in their own
// files after first paint. Deferred shows a still outline while a part loads,
// and a plain sentence if its file never arrives (a dropped connection, a
// deploy that replaced the file mid-visit). Without the boundary a failed
// load would unmount the whole page.

type LoadBoundaryProps = { what: string; anchorId?: string; children: ReactNode };

export class LoadBoundary extends Component<LoadBoundaryProps, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (this.state.failed) {
      return (
        <div id={this.props.anchorId} role="status" className="rounded-lg border border-border p-6">
          <p className="text-sm font-medium text-foreground">Could not load {this.props.what}.</p>
          <p className="mt-1 text-sm text-muted-foreground">
            Reload the page to try again. The rest of the page is unaffected.
          </p>
        </div>
      );
    }
    return this.props.children;
  }
}

export function Deferred({
  fallback,
  what,
  anchorId,
  children,
}: {
  /** The outline shown while the part loads. */
  fallback: ReactNode;
  /** Names the part in the failure message ("the map", "this chapter"). */
  what: string;
  /** An anchor the part would have carried, kept if it fails to load. */
  anchorId?: string;
  children: ReactNode;
}) {
  return (
    <LoadBoundary what={what} anchorId={anchorId}>
      <Suspense fallback={fallback}>{children}</Suspense>
    </LoadBoundary>
  );
}
