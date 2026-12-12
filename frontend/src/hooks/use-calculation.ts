"use client";

import { useEffect, useState } from "react";

import { errorMessage, isAbortError } from "@/lib/api/client";

const TYPING_PAUSE_MS = 250;

interface Answer<Result> {
  key: string;
  result: Result | null;
  error: string | null;
}

export interface CalculationState<Result> {
  /** For the current inputs, or for the previous ones while `isPending`. */
  result: Result | null;
  error: string | null;
  isPending: boolean;
}

/**
 * Has the backend calculate again, shortly after the last change of the inputs. A newer request
 * cancels the older one. `calculate` has to stay the same function between renders.
 */
export function useCalculation<Inputs, Result>(
  calculate: (inputs: Inputs, signal: AbortSignal) => Promise<Result>,
  inputs: Inputs | null,
  initial: { inputs: Inputs | null; result: Result | null },
): CalculationState<Result> {
  const key = inputs ? JSON.stringify(inputs) : null;
  const [answer, setAnswer] = useState<Answer<Result>>({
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
        const result = await calculate(JSON.parse(key) as Inputs, controller.signal);
        setAnswer({ key, result, error: null });
      } catch (error) {
        if (!isAbortError(error)) setAnswer({ key, result: null, error: errorMessage(error) });
      }
    }, TYPING_PAUSE_MS);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [calculate, key, isPending]);

  if (key === null) return { result: null, error: null, isPending: false };
  return { result: answer.result, error: isPending ? null : answer.error, isPending };
}
