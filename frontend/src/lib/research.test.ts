import { describe, expect, it } from "vitest";

import type { AnswerFigure, NotableChange, ResearchAnswer } from "@/lib/api/types";
import {
  answerTitle,
  canAsk,
  costText,
  differenceText,
  formatFigure,
  removedText,
  TOPICS,
} from "@/lib/research";

const figure = (unit: AnswerFigure["unit"], value: number) => ({ unit, value }) as AnswerFigure;
const change = (kind: NotableChange["kind"], difference: number | null) =>
  ({ kind, difference }) as NotableChange;
const topic = (id: string) => TOPICS.find((entry) => entry.id === id)!;

describe("figures in answers", () => {
  it("are formatted like everywhere else", () => {
    expect(formatFigure(figure("currency", 478.834e9), "USD")).toBe("$478.8B");
    expect(formatFigure(figure("per_share", 164.228), "USD")).toBe("$164.23");
    expect(formatFigure(figure("shares", 14.7e9), "USD")).toBe("14.7B shares");
    expect(formatFigure(figure("percent", -0.187), "USD")).toBe("-18.7%");
    expect(formatFigure(figure("multiple", 2.43), "USD")).toBe("2.4x");
  });
});

describe("notable changes", () => {
  it("tell points from percent", () => {
    expect(differenceText(change("points", -0.252))).toBe("-25.2 points");
    expect(differenceText(change("percent", 7.744))).toBe("+774.4%");
    expect(differenceText(change("percent", null))).toBe("no useful percentage");
  });
});

describe("answers", () => {
  it("say what was left out and why", () => {
    expect(removedText({})).toBeNull();
    expect(removedText({ no_source: 1 })).toBe("1 claim was left out: 1 had no source.");
    expect(removedText({ no_source: 1, quote_not_found: 2 })).toBe(
      "3 claims were left out: 1 had no source, 2 had a quote that isn't in the source.",
    );
  });

  it("are titled by the question", () => {
    expect(answerTitle({ topic: "question", question: "Why?" } as ResearchAnswer)).toBe("Why?");
    expect(answerTitle({ topic: "risks", question: "Long…" } as ResearchAnswer)).toBe(
      "Its main risks",
    );
  });

  it("show a rounded cost", () => {
    expect([0.0742, 0.002, 1.5, null].map(costText)).toEqual([
      "about 7 cents",
      "about 1 cent",
      "about $1.50",
      null,
    ]);
  });
});

describe("prepared questions", () => {
  const report = { url: "", filed: "", period_end: "", sections: ["Risk Factors"] };

  it("need their section of the annual report", () => {
    expect(canAsk(topic("risks"), { report, changes: [] })).toBe(true);
    expect(canAsk(topic("business"), { report, changes: [] })).toBe(false);
    expect(canAsk(topic("risks"), { report: null, changes: [] })).toBe(false);
    expect(canAsk(topic("assumptions"), { report: null, changes: [] })).toBe(true);
  });
});
