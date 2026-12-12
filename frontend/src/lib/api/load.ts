import { errorMessage } from "@/lib/api/client";

export type LoadResult<T> =
  | { kind: "found"; data: T }
  | { kind: "not-found" }
  | { kind: "error"; message: string };

/**
 * Waits for a request and turns expected failures (API down, SEC unreachable) into a result, so
 * that a page can show their message in place instead of crashing.
 */
export async function load<T>(request: Promise<T | null>): Promise<LoadResult<T>> {
  try {
    const data = await request;
    return data === null ? { kind: "not-found" } : { kind: "found", data };
  } catch (error) {
    return { kind: "error", message: errorMessage(error) };
  }
}
