import { useEffect, useLayoutEffect, useRef, useState } from "react";

const reducedMotion = () =>
  typeof window.matchMedia === "function" &&
  window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Drives the one fade a section gets as it scrolls into view.
 *
 *  Content starts visible and stays visible unless this hook can prove,
 *  before the first paint, that the element sits below the screen and that
 *  an observer will be there to bring it back. So a section can never be
 *  stuck invisible: with no JavaScript, no IntersectionObserver, reduced
 *  motion, or anything already on screen, it is simply shown.
 *
 *  threshold 0, not a ratio: a fractional threshold can never fire for an
 *  element taller than the viewport, which once left whole sections at
 *  opacity 0 on phones (spec 039). Any visible pixel reveals. */
export function useScrollReveal<T extends HTMLElement = HTMLDivElement>() {
  const ref = useRef<T>(null);
  const [state, setState] = useState<"shown" | "pending">("shown");

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || reducedMotion() || !("IntersectionObserver" in window)) return;
    if (el.getBoundingClientRect().top <= window.innerHeight) return;

    setState("pending");
    // Several entries can arrive in one callback (off, then on). Reading only
    // the first could miss the arrival and leave the section hidden.
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) {
        setState("shown");
        observer.disconnect();
      }
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  return { ref, state };
}

/** True once the element has come within `margin` of the viewport, and true
 *  from then on. Used to hold back work that only matters near the screen
 *  (downloading and starting the map). Tests and browsers without an
 *  observer get true at once. */
export function useNearViewport<T extends HTMLElement = HTMLDivElement>(margin = "100% 0px") {
  const ref = useRef<T>(null);
  const [near, setNear] = useState(
    () => import.meta.env.MODE === "test" || !("IntersectionObserver" in window),
  );

  useEffect(() => {
    const el = ref.current;
    if (near || !el) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setNear(true);
          observer.disconnect();
        }
      },
      { rootMargin: margin },
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [near, margin]);

  return { ref, near };
}
