"use client";

import { useSyncExternalStore } from "react";

/**
 * The current time (epoch milliseconds) for relative labels such as "5 minutes ago", updated
 * every 30 seconds while any component uses it.
 *
 * It is null during server rendering and hydration. Reading the clock while rendering would make
 * the server's HTML disagree with the browser's (and Next.js refuses it in prerendered pages), so
 * the clock is read only here: when the first component subscribes, and on each tick.
 */
const TICK_MS = 30_000;

const listeners = new Set<() => void>();
let nowMs: number | null = null;
let timer: ReturnType<typeof setInterval> | undefined;

function tick(): void {
  nowMs = Date.now();
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  if (timer === undefined) {
    tick();
    timer = setInterval(tick, TICK_MS);
  }
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0) {
      clearInterval(timer);
      timer = undefined;
      nowMs = null; // so a later subscriber never renders an outdated time
    }
  };
}

const getSnapshot = (): number | null => nowMs;
const getServerSnapshot = (): null => null;

export function useNow(): number | null {
  return useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
}
