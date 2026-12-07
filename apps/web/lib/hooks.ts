"use client";

import { useCallback, useEffect, useState } from "react";

import { ApiError, api, errorText, TERMINAL } from "./api";
import type { Extraction, ExtractionResult } from "./types";

/** Lost connection, a timeout or a server restart: worth trying again. A 404 or 403 is not. */
export function isTransient(err: unknown): boolean {
  return err instanceof ApiError && (err.status === 0 || err.status === 408 || err.status === 429 || err.status >= 500);
}

/** Wait before retry number ``attempt`` (1, 2, …): 1 s, 2 s, 4 s … at most 15 s. */
export function backoffMs(attempt: number): number {
  return Math.min(1000 * 2 ** Math.max(0, attempt - 1), 15_000);
}

/**
 * Poll an extraction until it finishes, then load its result. A lost connection does not end
 * the polling: it retries with backoff, keeps the last data on screen and sets ``reconnecting``.
 */
export function useExtraction(id: string | null) {
  const [extraction, setExtraction] = useState<Extraction | null>(null);
  const [result, setResult] = useState<ExtractionResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reconnecting, setReconnecting] = useState(false);
  const [tick, setTick] = useState(0);

  const reload = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    let stopped = false;
    let failures = 0;
    setExtraction(null);
    setResult(null);
    setError(null);
    setReconnecting(false);
    if (!id) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const connected = () => {
      failures = 0;
      setReconnecting(false);
      setError(null);
    };
    const poll = async () => {
      try {
        const e = await api.extraction(id);
        if (stopped) return;
        setExtraction(e);
        if (e.status === "succeeded") {
          const r = await api.result(id);
          if (stopped) return;
          connected();
          setResult(r);
          return;
        }
        connected();
        if (TERMINAL.includes(e.status)) return;
        timer = setTimeout(poll, 600);
      } catch (err) {
        if (stopped) return;
        if (isTransient(err)) {
          failures += 1;
          setReconnecting(true);
          timer = setTimeout(poll, backoffMs(failures));
        } else {
          setReconnecting(false);
          setError(errorText(err));
        }
      }
    };
    poll();
    return () => {
      stopped = true;
      if (timer) clearTimeout(timer);
    };
  }, [id, tick]);

  return { extraction, result, error, reconnecting, reload, setResult };
}

/**
 * Ask before the reviewer leaves while ``active`` (unsaved corrections, uploads still running):
 * closing or reloading the tab (the browser's own prompt) and following a link inside the app.
 */
export function useLeaveGuard(active: boolean, message: string) {
  useEffect(() => {
    if (!active) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      // Older browsers show the prompt only when returnValue is set.
      e.returnValue = "";
    };
    const onClick = (e: MouseEvent) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const link = (e.target as Element | null)?.closest?.("a[href]") as HTMLAnchorElement | null;
      if (!link || link.hasAttribute("download") || (link.target && link.target !== "_self")) return;
      const to = new URL(link.href, window.location.href);
      if (to.origin !== window.location.origin) return; // a full page load: beforeunload asks
      if (to.pathname === window.location.pathname && to.search === window.location.search) return;
      if (!window.confirm(message)) {
        e.preventDefault();
        e.stopPropagation();
      }
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    // Capture phase: runs before the app's own link handling, which skips prevented clicks.
    document.addEventListener("click", onClick, true);
    return () => {
      window.removeEventListener("beforeunload", onBeforeUnload);
      document.removeEventListener("click", onClick, true);
    };
  }, [active, message]);
}

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    fn()
      .then((d) => alive && (setData(d), setError(null)))
      .catch((e) => alive && setError(errorText(e)))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { data, error, loading, reload: () => setTick((t) => t + 1), setData };
}

// --- JSON path helpers ("line_items[0].amount") ---------------------------------------------

type Key = string | number;

export function parsePath(path: string): Key[] {
  const keys: Key[] = [];
  for (const part of path.split(".")) {
    const m = part.match(/^([^[\]]+)((?:\[\d+\])*)$/);
    if (!m) {
      keys.push(part);
      continue;
    }
    keys.push(m[1]);
    for (const idx of m[2].matchAll(/\[(\d+)\]/g)) keys.push(Number(idx[1]));
  }
  return keys;
}

export function getAt(obj: unknown, path: string): unknown {
  let cur: unknown = obj;
  for (const k of parsePath(path)) {
    if (cur == null || typeof cur !== "object") return undefined;
    cur = (cur as Record<Key, unknown>)[k];
  }
  return cur;
}

export function setAt<T extends Record<string, unknown>>(obj: T, path: string, value: unknown): T {
  const copy: Record<string, unknown> = structuredClone(obj);
  const keys = parsePath(path);
  let cur: Record<Key, unknown> = copy;
  keys.forEach((k, i) => {
    if (i === keys.length - 1) {
      cur[k] = value;
      return;
    }
    if (cur[k] == null || typeof cur[k] !== "object") cur[k] = typeof keys[i + 1] === "number" ? [] : {};
    cur = cur[k] as Record<Key, unknown>;
  });
  return copy as T;
}

export function formatValue(v: unknown): string {
  if (v === null || v === undefined) return "";
  if (typeof v === "number") return Number.isInteger(v) ? String(v) : String(Math.round(v * 1e6) / 1e6);
  if (typeof v === "boolean") return v ? "true" : "false";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

const AMOUNT = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 4, useGrouping: true });
const PLAIN_NUMBER = /^-?\d+(?:\.\d+)?$/;

/**
 * An amount for reading (never for an input or a request): thousands separators, at least two
 * decimals and every significant decimal up to four, and the currency code when it is known.
 * 702.5 → "702.50", 1201.36 → "1,201.36", 10.005 → "10.005", with "USD" → "USD 1,201.36".
 * Anything that is not a number is shown as it is.
 */
export function formatAmount(v: unknown, currency?: unknown): string {
  const n = typeof v === "number" ? v : typeof v === "string" && PLAIN_NUMBER.test(v.trim()) ? Number(v.trim()) : NaN;
  if (v === null || v === undefined || !Number.isFinite(n)) return formatValue(v);
  const code = typeof currency === "string" && /^[A-Z]{3}$/.test(currency) ? currency : null;
  return code ? `${code} ${AMOUNT.format(n)}` : AMOUNT.format(n);
}

// Money fields of the built-in templates (by their last path part, e.g. line_items[0].amount).
const AMOUNT_FIELDS = new Set([
  "subtotal",
  "tax",
  "total_amount",
  "amount",
  "unit_price",
  "shipping",
  "tip",
  "opening_balance",
  "closing_balance",
  "total_credits",
  "total_debits",
  "debit",
  "credit",
  "balance",
  "contract_value",
  "premium_amount",
  "deductible",
  "coverage_limit",
  "previous_balance",
  "payments_received",
  "current_charges",
  "total_amount_due",
]);

export function isAmountField(path: string): boolean {
  const leaf = path.split(".").pop() ?? "";
  return AMOUNT_FIELDS.has(leaf.replace(/\[\d+\]$/, ""));
}

export function humanize(name: string): string {
  return name.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export function timeAgo(iso: string): string {
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(iso).toLocaleString();
}
