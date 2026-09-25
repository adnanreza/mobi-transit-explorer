/**
 * Arriving from another site with a section anchor (for example /#map) used
 * to land at the top of the page: the browser looks for the fragment's
 * element before React has rendered it, finds nothing, and never looks again.
 *
 * So once the app mounts, jump to the named section, and keep it in place
 * while the sections above it finish sizing (charts, fonts, the lazily
 * loaded map), because every one of them pushes the target down. The pinning
 * ends on the reader's first scroll, key or tap, or after `settleMs`, so it
 * never fights someone who has started reading.
 *
 * The jump is instant, like the browser's own anchor jump, whatever
 * `scroll-behavior` the page sets. `scrollIntoView` honours
 * `scroll-margin-top`, so the sticky header stays clear of the heading.
 */
export function scrollToHashOnLoad(settleMs = 2500): () => void {
  const id = decodeURIComponent(window.location.hash.slice(1));
  if (!id) return () => {};

  let stopped = false;
  const jump = () => {
    if (stopped) return;
    document.getElementById(id)?.scrollIntoView({ block: "start", behavior: "instant" });
  };

  const intents = ["wheel", "touchstart", "keydown", "pointerdown"] as const;
  const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(jump);
  observer?.observe(document.body);
  const frame = requestAnimationFrame(() => requestAnimationFrame(jump));
  const timer = window.setTimeout(() => stop(), settleMs);

  function stop() {
    if (stopped) return;
    stopped = true;
    observer?.disconnect();
    cancelAnimationFrame(frame);
    window.clearTimeout(timer);
    for (const type of intents) window.removeEventListener(type, stop);
  }
  for (const type of intents) window.addEventListener(type, stop, { passive: true });

  return stop;
}
