"use client";

import { createContext, type ReactNode, useContext, useEffect, useState } from "react";

import { errorMessage, getSystemStatus, isAbortError } from "@/lib/api/client";
import type { SystemStatus } from "@/lib/api/types";

/** How often to re-check, so indicators update when the data source changes (no reload needed). */
const REFRESH_MS = 30_000;

export interface SystemStatusState {
  /** The last successful /api/status response; null until one arrives. */
  status: SystemStatus | null;
  /** Why the latest check failed; null once a check succeeds. */
  error: string | null;
}

const INITIAL_STATE: SystemStatusState = { status: null, error: null };

const SystemStatusContext = createContext<SystemStatusState>(INITIAL_STATE);

/** Polls the API's status endpoint and shares the result with every component that needs it. */
export function SystemStatusProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<SystemStatusState>(INITIAL_STATE);

  useEffect(() => {
    let controller: AbortController | undefined;

    async function check() {
      controller?.abort();
      controller = new AbortController();
      try {
        const status = await getSystemStatus(controller.signal);
        setState({ status, error: null });
      } catch (error) {
        if (isAbortError(error)) return;
        setState((previous) => ({ ...previous, error: errorMessage(error) }));
      }
    }

    void check();
    const timer = setInterval(() => void check(), REFRESH_MS);
    return () => {
      clearInterval(timer);
      controller?.abort();
    };
  }, []);

  return <SystemStatusContext value={state}>{children}</SystemStatusContext>;
}

export function useSystemStatus(): SystemStatusState {
  return useContext(SystemStatusContext);
}
