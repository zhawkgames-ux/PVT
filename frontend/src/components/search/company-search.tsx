"use client";

import { Search } from "lucide-react";
import { useRouter } from "next/navigation";
import {
  type ChangeEvent,
  type KeyboardEvent as ReactKeyboardEvent,
  useEffect,
  useEffectEvent,
  useId,
  useRef,
  useState,
} from "react";

import { Badge } from "@/components/ui/badge";
import { Kbd } from "@/components/ui/kbd";
import { SourceBadge } from "@/components/ui/source-badge";
import { errorMessage, isAbortError, searchCompanies } from "@/lib/api/client";
import type { CompanySearchResponse, CompanySearchResult } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { companyHref } from "@/lib/modules";

const DEBOUNCE_MS = 150;
const RESULT_LIMIT = 8;

/** The latest finished search: its results, or why it failed. */
type Outcome = { term: string; response: CompanySearchResponse } | { term: string; error: string };

/** The search in the top bar: choosing a company opens its page. */
export function CompanySearch() {
  const router = useRouter();
  return (
    <CompanyPicker
      label="Search companies by ticker or name"
      placeholder="Search ticker or company"
      isMainSearch
      onChoose={(company) => router.push(companyHref(company.ticker))}
    />
  );
}

/**
 * A search box for companies, built as an ARIA combobox.
 *
 * Typing searches tickers and names after a short pause. ↑/↓ choose a result, Enter opens it,
 * Escape closes the list. "/" or ⌘K / Ctrl+K focus the main search from anywhere on the page.
 */
export function CompanyPicker({
  label,
  placeholder,
  isMainSearch = false,
  onChoose,
}: {
  label: string;
  placeholder: string;
  isMainSearch?: boolean;
  onChoose: (company: CompanySearchResult) => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  // Enter was pressed before the results for the current text arrived: open the first one then.
  const openWhenReadyRef = useRef(false);
  const id = useId();
  const listboxId = `${id}-listbox`;
  const optionId = (index: number) => `${id}-option-${index}`;

  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [attempt, setAttempt] = useState(0); // incrementing it re-runs a failed search

  const term = query.trim();
  const current = outcome !== null && outcome.term === term ? outcome : null;
  const searching = term !== "" && current === null;
  // While a new search runs, the previous results stay on screen (dimmed) instead of flashing.
  const response = outcome !== null && "response" in outcome ? outcome.response : null;
  const results = response?.results ?? [];
  const error = current !== null && "error" in current ? current.error : null;
  const active = results.length > 0 ? Math.min(activeIndex, results.length - 1) : -1;
  const showPanel = open && term !== "";
  const showResults = showPanel && error === null && results.length > 0;

  function openCompany(company: CompanySearchResult) {
    openWhenReadyRef.current = false;
    setQuery("");
    setOutcome(null);
    setOpen(false);
    if (isMainSearch) inputRef.current?.blur(); // otherwise more companies may follow
    onChoose(company);
  }

  function retry() {
    setOutcome(null);
    setAttempt((count) => count + 1);
  }

  const openFirstIfRequested = useEffectEvent((found: CompanySearchResponse) => {
    if (!openWhenReadyRef.current) return;
    openWhenReadyRef.current = false;
    const first = found.results[0];
    if (first) openCompany(first);
  });

  // Search after a short pause in typing. A newer search cancels the older request.
  useEffect(() => {
    if (term === "") return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      searchCompanies(term, { limit: RESULT_LIMIT, signal: controller.signal }).then(
        (found) => {
          setOutcome({ term, response: found });
          openFirstIfRequested(found);
        },
        (reason: unknown) => {
          if (isAbortError(reason)) return;
          openWhenReadyRef.current = false;
          setOutcome({ term, error: errorMessage(reason) });
        },
      );
    }, DEBOUNCE_MS);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [term, attempt]);

  // "/" (outside text fields) and ⌘K / Ctrl+K jump to the search box.
  useEffect(() => {
    if (!isMainSearch) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (typeof event.key !== "string") return; // autofill fires keydown events without a key
      const commandK =
        event.key.toLowerCase() === "k" && (event.metaKey || event.ctrlKey) && !event.altKey;
      const slash =
        event.key === "/" &&
        !event.metaKey &&
        !event.ctrlKey &&
        !event.altKey &&
        !isTextField(event.target);
      if (!commandK && !slash) return;
      event.preventDefault();
      inputRef.current?.focus();
      inputRef.current?.select();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isMainSearch]);

  function handleChange(event: ChangeEvent<HTMLInputElement>) {
    const value = event.target.value;
    setQuery(value);
    setActiveIndex(0);
    setOpen(true);
    openWhenReadyRef.current = false;
    if (value.trim() === "") setOutcome(null);
  }

  function handleKeyDown(event: ReactKeyboardEvent<HTMLInputElement>) {
    switch (event.key) {
      case "ArrowDown":
      case "ArrowUp": {
        event.preventDefault();
        setOpen(true);
        if (results.length === 0) return;
        const step = event.key === "ArrowDown" ? 1 : -1;
        setActiveIndex((active + step + results.length) % results.length);
        return;
      }
      case "Enter": {
        if (event.nativeEvent.isComposing) return; // confirming an input-method composition
        event.preventDefault();
        if (term === "") return;
        if (current !== null && "response" in current) {
          const choice = current.response.results[active];
          if (choice) openCompany(choice);
          return;
        }
        // Results for this text aren't here yet, or the last attempt failed: open the first
        // result as soon as the search finishes.
        openWhenReadyRef.current = true;
        if (error !== null) retry();
        setOpen(true);
        return;
      }
      case "Escape":
        if (showPanel) {
          event.preventDefault();
          setOpen(false);
        } else if (query !== "") {
          setQuery("");
          setOutcome(null);
        } else {
          inputRef.current?.blur();
        }
        return;
    }
  }

  const announcement = !showPanel || searching
    ? ""
    : (error ?? `${results.length} ${results.length === 1 ? "result" : "results"}`);

  return (
    <div className="relative">
      <Search
        aria-hidden
        className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-ink-subtle"
      />
      <input
        ref={inputRef}
        type="text"
        role="combobox"
        aria-label={label}
        aria-autocomplete="list"
        aria-expanded={showResults}
        aria-controls={listboxId}
        aria-activedescendant={showResults && active >= 0 ? optionId(active) : undefined}
        autoComplete="off"
        autoCapitalize="none"
        autoCorrect="off"
        spellCheck={false}
        enterKeyHint="go"
        placeholder={placeholder}
        value={query}
        onChange={handleChange}
        onKeyDown={handleKeyDown}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        className="h-8 w-full rounded-md border border-line bg-canvas pl-8 pr-8 text-[13px] text-ink placeholder:text-ink-subtle hover:border-line-strong focus:border-accent focus-visible:outline-none"
      />
      {query === "" && isMainSearch ? (
        <span className="pointer-events-none absolute right-2 top-1/2 hidden -translate-y-1/2 sm:flex">
          <Kbd>/</Kbd>
        </span>
      ) : null}

      <div
        hidden={!showPanel}
        className={cx(
          "absolute inset-x-0 top-full z-50 mt-1 overflow-hidden rounded-md border border-line-strong bg-panel-raised shadow-xl shadow-black/40",
          isMainSearch && "max-sm:fixed max-sm:inset-x-2 max-sm:top-[3.25rem]",
        )}
      >
        <ul
          id={listboxId}
          role="listbox"
          aria-label="Companies"
          hidden={!showResults}
          className={cx("max-h-[min(20rem,60vh)] overflow-y-auto py-1", searching && "opacity-60")}
        >
          {showResults
            ? results.map((item, index) => (
                <li
                  key={item.ticker}
                  id={optionId(index)}
                  role="option"
                  aria-selected={index === active}
                  // Keep focus in the input so the list doesn't close before the click lands.
                  onMouseDown={(event) => event.preventDefault()}
                  onMouseMove={() => {
                    if (index !== active) setActiveIndex(index);
                  }}
                  onClick={() => openCompany(item)}
                  className={cx(
                    "flex cursor-pointer items-center gap-3 px-3 py-1.5",
                    index === active && "bg-accent/10",
                  )}
                >
                  <span className="w-16 shrink-0 font-mono text-[13px] font-medium text-accent">
                    {item.ticker}
                  </span>
                  <span className="min-w-0 flex-1 truncate text-[13px] text-ink">{item.name}</span>
                  {response?.source.is_mock ? (
                    <Badge tone="caution">Mock</Badge>
                  ) : item.exchange ? (
                    <span className="shrink-0 text-[11px] text-ink-subtle">{item.exchange}</span>
                  ) : null}
                </li>
              ))
            : null}
        </ul>

        {showPanel && error !== null ? (
          <div className="flex items-start justify-between gap-3 px-3 py-2.5 text-[13px] text-down">
            <span>{error}</span>
            <button
              type="button"
              onMouseDown={(event) => event.preventDefault()}
              onClick={retry}
              className="shrink-0 text-[12px] font-medium text-ink underline-offset-2 hover:underline"
            >
              Retry
            </button>
          </div>
        ) : null}

        {showPanel && error === null && results.length === 0 ? (
          <div className="px-3 py-2.5 text-[13px] text-ink-muted">
            <p>{searching ? "Searching…" : `No companies match “${term}”.`}</p>
            {!searching && response?.source.is_mock === false ? (
              <p className="mt-0.5 text-[12px] text-ink-subtle">
                The SEC uses legal names, so Google is listed as Alphabet.
              </p>
            ) : null}
          </div>
        ) : null}

        {showPanel && response !== null && error === null ? (
          <div className="border-t border-line px-3 py-2 text-[11px] leading-4 text-ink-subtle">
            <div className="flex items-center justify-between gap-3">
              <span className="flex items-center gap-1.5">
                Source <SourceBadge source={response.source} />
              </span>
              <span className="hidden items-center gap-1 sm:flex">
                <Kbd>↑</Kbd>
                <Kbd>↓</Kbd> select <Kbd>↵</Kbd> open <Kbd>esc</Kbd> close
              </span>
            </div>
            {response.source.notice ? (
              <p className="mt-1.5 text-caution">{response.source.notice}</p>
            ) : null}
          </div>
        ) : null}
      </div>

      <p aria-live="polite" className="sr-only">
        {announcement}
      </p>
    </div>
  );
}

function isTextField(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return (
    target.isContentEditable ||
    target instanceof HTMLInputElement ||
    target instanceof HTMLTextAreaElement ||
    target instanceof HTMLSelectElement
  );
}
