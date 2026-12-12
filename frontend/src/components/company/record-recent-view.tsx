"use client";

import { useEffect } from "react";

import { recordRecentCompany } from "@/hooks/use-recent-companies";

/** Adds the company on screen to "recently viewed" (browser-local). Renders nothing. */
export function RecordRecentView({
  ticker,
  name,
  isMock,
}: {
  ticker: string;
  name: string;
  isMock: boolean;
}) {
  useEffect(() => {
    recordRecentCompany({ ticker, name, isMock });
  }, [ticker, name, isMock]);

  return null;
}
