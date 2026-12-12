/**
 * The Comps page's state: which peers, which prices and debts the user entered, and how that
 * becomes a request. Multiples and values are calculated in the backend (app/finance/comps.py).
 */

import type { CompsRequest, CompsResponse, CompsRow, MultipleId } from "@/lib/api/types";
import type { Entry, FieldUnit } from "@/lib/dcf";
import { formatTableMultiple, MISSING } from "@/lib/format";

export const MOST_PEERS = 12; // the backend's limit

export const MULTIPLES: ReadonlyArray<{ id: MultipleId; label: string; basis: string }> = [
  { id: "ev_revenue", label: "EV / Revenue", basis: "Revenue" },
  { id: "ev_ebitda", label: "EV / EBITDA", basis: "EBITDA" },
  { id: "ev_ebit", label: "EV / EBIT", basis: "Operating income" },
  { id: "price_earnings", label: "P / E", basis: "Net income" },
  { id: "price_book", label: "P / B", basis: "Book equity" },
];

export const PRICE: FieldUnit = { perUnit: 1, digits: 2, suffix: "" };
export const MILLIONS: FieldUnit = { perUnit: 1e-6, digits: 1, suffix: "" };

/** Null in `prices` and `debts` is a field the user has emptied, or text that isn't a number. */
export interface CompsForm {
  peers: string[];
  prices: Record<string, Entry>;
  debts: Record<string, Entry>;
}

/** The peers in the page's address, or null when it names none and suggestions are welcome. */
export function parsePeers(param: string | string[] | undefined): string[] | null {
  if (param === undefined) return null;
  const tickers = [param]
    .flat()
    .join(",")
    .split(",")
    .map((ticker) => ticker.trim().toUpperCase())
    .filter((ticker) => ticker !== "" && ticker.length <= 20);
  return [...new Set(tickers)].slice(0, MOST_PEERS);
}

/** The address that brings these peers back, for example after a reload. */
export function peersHref(path: string, peers: string[]): string {
  return `${path}?peers=${peers.map(encodeURIComponent).join(",")}`;
}

export function addPeer(form: CompsForm, ticker: string, target: string): CompsForm {
  const isPossible =
    ticker !== target && !form.peers.includes(ticker) && form.peers.length < MOST_PEERS;
  return isPossible ? { ...form, peers: [...form.peers, ticker] } : form;
}

export function removePeer(form: CompsForm, ticker: string): CompsForm {
  return { ...form, peers: form.peers.filter((peer) => peer !== ticker) };
}

/** Undefined takes the entry back, so that the market price counts again. */
export function setEntry(
  form: CompsForm,
  kind: "prices" | "debts",
  ticker: string,
  value: Entry | undefined,
): CompsForm {
  const entries = { ...form[kind] };
  if (value === undefined) delete entries[ticker];
  else entries[ticker] = value;
  return { ...form, [kind]: entries };
}

/** What the backend needs. It knows nothing of fields that are empty or make no sense. */
export function toRequest(form: CompsForm, target: string): CompsRequest {
  const tickers = [target, ...form.peers];
  const usable = (entries: Record<string, Entry>, isValid: (value: number) => boolean) =>
    Object.fromEntries(
      Object.entries(entries).filter(
        (entry): entry is [string, number] =>
          tickers.includes(entry[0]) && entry[1] !== null && isValid(entry[1]),
      ),
    );
  return {
    peers: form.peers,
    prices: usable(form.prices, (price) => price > 0),
    debts: usable(form.debts, (debt) => debt >= 0),
  };
}

/** Companies whose report shows no debt, so that the user has to say what it is. */
export function needsDebt(row: CompsRow): boolean {
  return row.period !== null && row.debt_origin !== "reported" && !row.is_financial;
}

/** Chosen peers that the backend left out: other share classes of a company already there. */
export function leftOut(peers: string[], response: CompsResponse): string[] {
  const shown = response.peers.map((row) => row.ticker);
  return peers.filter((ticker) => !shown.includes(ticker));
}

/** "12.3x", "NM" for a multiple without meaning, and a dash for one that isn't available. */
export function multipleText(row: CompsRow, id: MultipleId): string {
  const multiple = row.multiples[id];
  if (multiple?.status === "not_meaningful") return "NM";
  return multiple ? formatTableMultiple(multiple.value) : MISSING;
}

/** 0.123 -> "+12%", the distance between a value and the price. */
export function distanceText(ratio: number | null): string {
  if (ratio === null) return MISSING;
  const percent = Math.round(ratio * 100);
  return `${percent > 0 ? "+" : percent < 0 ? "−" : ""}${Math.abs(percent)}%`;
}
