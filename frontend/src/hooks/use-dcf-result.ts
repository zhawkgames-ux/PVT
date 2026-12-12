"use client";

import { useEffect, useState } from "react";

import { calculateDcf, errorMessage, isAbortError } from "@/lib/api/client";
import type { DcfInputs, DcfResult } from "@/lib/api/types";

const TYPING_PAUSE_MS = 250;

interface Answer {
  key: string;
  result: DcfResult | null;
  error: string | null;
}

export interface DcfState {
  /** For the current inputs, or for the previous ones while `isPending`. */
  result: DcfResult | null;
  error: string | null;
  isPending: boolean;
}

/** Has the backend value the inputs, shortly after the last change. */
export function useDcfResult(
  inputs: DcfInputs | null,
  initial: { inputs: DcfInputs | null; result: DcfResult | null },
): DcfState {
  const key = inputs ? JSON.stringify(inputs) : null;
  const [answer, setAnswer] = useState<Answer>({
    key: initial.result ? JSON.stringify(initial.inputs) : "",
    result: initial.result,
    error: null,
  });
  const isPending = key !== null && answer.key !== key;

  useEffect(() => {
    if (!isPending || key === null) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const result = await calculateDcf(JSON.parse(key) as DcfInputs, controller.signal);
        setAnswer({ key, result, error: null });
      } catch (error) {
        if (!isAbortError(error)) setAnswer({ key, result: null, error: errorMessage(error) });
      }
    }, TYPING_PAUSE_MS);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [key, isPending]);

  if (key === null) return { result: null, error: null, isPending: false };
  return { result: answer.result, error: isPending ? null : answer.error, isPending };
}
