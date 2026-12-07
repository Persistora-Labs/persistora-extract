"use client";

import { useEffect, useRef, useState } from "react";

/** A code block with a copy button. Copying uses the Clipboard API and falls back to selecting the text. */
export function CodeBlock({
  code,
  label,
  caption = label,
  className = "",
}: {
  code: string;
  /** Accessible name of the code and its copy button. */
  label?: string;
  /** Visible text above the code (defaults to the label). */
  caption?: string;
  className?: string;
}) {
  const [state, setState] = useState<"idle" | "copied" | "select">("idle");
  const pre = useRef<HTMLPreElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  useEffect(() => () => clearTimeout(timer.current), []);

  async function copy() {
    try {
      await navigator.clipboard.writeText(code);
      setState("copied");
    } catch {
      // No clipboard access (insecure context or permission denied): select the text instead.
      const el = pre.current;
      const selection = window.getSelection();
      if (el && selection) {
        const range = document.createRange();
        range.selectNodeContents(el);
        selection.removeAllRanges();
        selection.addRange(range);
      }
      setState("select");
    }
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setState("idle"), 2500);
  }

  return (
    <div className={`overflow-hidden rounded-lg bg-slate-900 ${className}`}>
      <div className="flex items-center justify-between gap-3 border-b border-slate-700/70 py-1.5 pr-2 pl-4">
        <span className="truncate text-xs text-slate-400">{caption}</span>
        <button
          type="button"
          onClick={copy}
          className="shrink-0 rounded-md border border-slate-600 bg-slate-800 px-2.5 py-1 text-xs font-medium text-slate-100 hover:bg-slate-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-400"
          aria-label={label ? `Copy: ${label}` : "Copy to clipboard"}
        >
          {state === "copied" ? "Copied" : state === "select" ? "Press Ctrl+C" : "Copy"}
        </button>
      </div>
      {/* Focusable so keyboard users can scroll long lines sideways. */}
      <pre
        ref={pre}
        className="code rounded-none focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-indigo-400"
        aria-label={label}
        tabIndex={0}
      >
        {code}
      </pre>
      <span className="sr-only" role="status" aria-live="polite">
        {state === "copied" ? "Copied to clipboard" : state === "select" ? "Text selected; press Ctrl+C or Cmd+C to copy" : ""}
      </span>
    </div>
  );
}
