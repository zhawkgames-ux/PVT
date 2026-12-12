"use client";

import { useSyncExternalStore } from "react";

import {
  addRecent,
  parseRecent,
  RECENT_STORAGE_KEY,
  type RecentCompany,
} from "@/lib/recent-companies";

/**
 * Recently viewed companies, kept in this browser's localStorage. Components re-render when the
 * list changes in this tab (a custom event) or in another tab (the browser's storage event).
 */

const CHANGE_EVENT = "vt:recent-companies-changed";
const EMPTY: readonly RecentCompany[] = [];

// localStorage holds a string. Parse it only when it changes, so repeated reads return the same
// array: useSyncExternalStore requires a stable snapshot.
let cachedRaw: string | null = null;
let cachedList: readonly RecentCompany[] = EMPTY;

function readRaw(): string | null {
  try {
    return window.localStorage.getItem(RECENT_STORAGE_KEY);
  } catch {
    return null; // storage disabled, e.g. in some private browsing modes
  }
}

function getSnapshot(): readonly RecentCompany[] {
  const raw = readRaw();
  if (raw !== cachedRaw) {
    cachedRaw = raw;
    cachedList = parseRecent(raw);
  }
  return cachedList;
}

function getServerSnapshot(): readonly RecentCompany[] {
  return EMPTY;
}

function subscribe(onChange: () => void): () => void {
  const onStorage = (event: StorageEvent) => {
    if (event.key === null || event.key === RECENT_STORAGE_KEY) onChange();
  };
  window.addEventListener(CHANGE_EVENT, onChange);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(CHANGE_EVENT, onChange);
    window.removeEventListener("storage", onStorage);
  };
}

export function useRecentCompanies(): readonly RecentCompany[] {
  return useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
}

function save(list: readonly RecentCompany[] | null): void {
  try {
    if (list === null) window.localStorage.removeItem(RECENT_STORAGE_KEY);
    else window.localStorage.setItem(RECENT_STORAGE_KEY, JSON.stringify(list));
  } catch {
    // Storage is full or disabled. The list is only a convenience, so losing it is fine.
  }
  window.dispatchEvent(new Event(CHANGE_EVENT));
}

/** Call from an effect or an event handler, never while rendering: it reads the clock. */
export function recordRecentCompany(company: Omit<RecentCompany, "viewedAt">): void {
  save(addRecent(getSnapshot(), { ...company, viewedAt: new Date().toISOString() }));
}

export function clearRecentCompanies(): void {
  save(null);
}
