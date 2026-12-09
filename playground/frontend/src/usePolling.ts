import { useEffect, useRef } from "react";

/** Calls fn now and then every intervalMs while active. */
export function usePolling(fn: () => void, intervalMs: number, active: boolean) {
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => {
    if (!active) return;
    ref.current();
    const timer = setInterval(() => ref.current(), intervalMs);
    return () => clearInterval(timer);
  }, [intervalMs, active]);
}
