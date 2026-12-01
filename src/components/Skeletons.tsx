import type { HTMLAttributes } from "react";
import { cn } from "@/lib/utils";

// Still outlines for content that has not arrived yet. They hold about the
// space the real content will take, so the page moves little when it lands. They
// do not pulse: an outline that animates forever off screen costs the
// compositor work for nothing, and the page once ran 215 of them at a time.
// All are aria-hidden; the real content carries the semantics.

/** One block of an outline. */
export function Ghost({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div aria-hidden="true" className={cn("rounded-md bg-muted-foreground/10", className)} {...props} />;
}

/** A faint street grid that reads as "map" without drawing anything specific. */
export function MapSkeleton({ className }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={cn("relative h-full w-full overflow-hidden bg-muted", className)}
    >
      <div className="absolute inset-0 grid grid-cols-6 grid-rows-8">
        {Array.from({ length: 48 }).map((_, i) => (
          <div key={i} className="border-b border-r border-border/50" />
        ))}
      </div>
      <div className="absolute inset-0 flex items-center justify-center">
        <span className="h-4 w-4 rounded-full bg-muted-foreground/30" />
      </div>
    </div>
  );
}

/** The outline of a whole section that is still loading: a headline, a
 *  paragraph and a large block, at roughly the section's height. */
export function SectionGhost({ className }: { className?: string }) {
  return (
    <div aria-hidden="true" className={cn("min-h-[32rem]", className)}>
      <Ghost className="h-9 w-2/3 max-w-xl sm:h-12" />
      <Ghost className="mt-6 h-4 w-full max-w-2xl" />
      <Ghost className="mt-3 h-4 w-5/6 max-w-xl" />
      <Ghost className="mt-10 h-72 w-full" />
    </div>
  );
}
