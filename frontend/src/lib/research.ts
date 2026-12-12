/** The Research page: labels, and how figures and changes are written. */

import type {
  AnswerFigure,
  NotableChange,
  ResearchAnswer,
  ResearchResponse,
  ResearchTopic,
} from "@/lib/api/types";
import { formatCompactAmount, formatPercent, formatPrice, formatTableMultiple } from "@/lib/format";

/** The prepared questions. `needs` is the section of the annual report without which none works. */
export const TOPICS: ReadonlyArray<{
  id: Exclude<ResearchTopic, "question">;
  label: string;
  needs: string | null;
}> = [
  { id: "business", label: "What does it do?", needs: "Business" },
  {
    id: "performance",
    label: "Explain its performance",
    needs: "Management's Discussion and Analysis",
  },
  { id: "changes", label: "Explain the changes", needs: "Management's Discussion and Analysis" },
  { id: "risks", label: "Find its main risks", needs: "Risk Factors" },
  { id: "assumptions", label: "Review my DCF assumptions", needs: null },
];

const TITLES: Record<Exclude<ResearchTopic, "question">, string> = {
  business: "What the company does",
  performance: "How it performed, and why",
  changes: "Reasons for the notable changes",
  risks: "Its main risks",
  assumptions: "The DCF assumptions and the past",
};

const REASONS: Record<string, string> = {
  no_source: "had no source",
  unknown_figure: "referred to a figure that doesn't exist",
  quote_not_found: "had a quote that isn't in the source",
  unsupported_number: "contained a number that isn't in its source",
};

export function answerTitle(answer: ResearchAnswer): string {
  return answer.topic === "question" ? answer.question : TITLES[answer.topic];
}

export function canAsk(
  topic: (typeof TOPICS)[number],
  data: Pick<ResearchResponse, "report" | "changes">,
): boolean {
  if (topic.id === "changes" && data.changes.length === 0) return false;
  return topic.needs === null || (data.report?.sections.includes(topic.needs) ?? false);
}

export function formatFigure(figure: AnswerFigure, currency: string | null): string {
  switch (figure.unit) {
    case "currency":
      return formatCompactAmount(figure.value, currency);
    case "per_share":
      return formatPrice(figure.value, currency);
    case "shares":
      return `${formatCompactAmount(figure.value, null)} shares`;
    case "percent":
      return formatPercent(figure.value);
    case "multiple":
      return formatTableMultiple(figure.value);
  }
}

/** "2 claims were left out: 1 had no source, 1 ..." Null when nothing was removed. */
export function removedText(removed: ResearchAnswer["removed"]): string | null {
  const entries = Object.entries(removed).filter(([, count]) => count > 0);
  const total = entries.reduce((sum, [, count]) => sum + count, 0);
  if (total === 0) return null;
  const reasons = entries.map(([reason, count]) => `${count} ${REASONS[reason] ?? reason}`);
  return `${total} ${total === 1 ? "claim was" : "claims were"} left out: ${reasons.join(", ")}.`;
}

export function changeValue(
  value: number,
  unit: NotableChange["unit"],
  currency: string | null,
): string {
  if (unit === "percent") return formatPercent(value);
  return formatCompactAmount(value, unit === "currency" ? currency : null);
}

/** "+17.8 points", "-38.8%", or words where a percentage would mean nothing. */
export function differenceText({ difference, kind }: NotableChange): string {
  if (difference === null) return "no useful percentage";
  const sign = difference > 0 ? "+" : "-";
  const size = (Math.abs(difference) * 100).toLocaleString("en-US", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
  return kind === "points" ? `${sign}${size} points` : `${sign}${size}%`;
}

/** 0.0742 -> "about 7 cents". */
export function costText(cost: number | null): string | null {
  if (cost === null) return null;
  if (cost >= 1) return `about $${cost.toFixed(2)}`;
  const cents = Math.max(1, Math.round(cost * 100));
  return `about ${cents} ${cents === 1 ? "cent" : "cents"}`;
}
