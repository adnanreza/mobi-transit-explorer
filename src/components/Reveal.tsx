import type { ReactNode } from "react";
import { useScrollReveal } from "@/hooks/useScrollReveal";
import { cn } from "@/lib/utils";

/** Fades a section in once, as its first pixel scrolls onto the screen.
 *  Opacity only, 300ms, no movement and no nesting: one Reveal per section.
 *  The rule lives in index.css (.reveal). */
export function Reveal({ children, className }: { children: ReactNode; className?: string }) {
  const { ref, state } = useScrollReveal<HTMLDivElement>();
  return (
    <div ref={ref} data-reveal={state} className={cn("reveal", className)}>
      {children}
    </div>
  );
}
