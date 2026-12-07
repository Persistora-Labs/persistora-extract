"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import { api } from "@/lib/api";
import type { ExtractionResult, FieldResult } from "@/lib/types";

/**
 * Shows the document next to the extracted values. For PDFs and images the page preview is
 * rendered by the server and evidence bounding boxes are drawn on top (coordinates are in page
 * units, so they are placed as percentages and stay aligned at any size). Formats without
 * geometry (DOCX, XLSX, CSV, TXT, HTML) show the parsed text with the evidence line highlighted
 * instead; no boxes are invented.
 *
 * Page images come from the API (`documentId`) or, on the public website, from static files
 * (`pageImageUrl`).
 */
export function DocumentPreview({
  documentId,
  pageImageUrl,
  result,
  selected,
  onSelect,
  focusableBoxes = true,
}: {
  documentId?: string;
  pageImageUrl?: (page: number) => string;
  result: Pick<ExtractionResult, "document" | "fields">;
  selected: string | null;
  onSelect: (path: string) => void;
  focusableBoxes?: boolean;
}) {
  const pages = result.document.pages;
  const selectedField = result.fields.find((f) => f.path === selected);
  const [page, setPage] = useState(selectedField?.evidence?.page ?? 1);
  const [images, setImages] = useState<Record<number, string>>({});
  const [imageError, setImageError] = useState<string | null>(null);
  const urls = useRef<string[]>([]);
  const scroller = useRef<HTMLDivElement>(null);
  const hasGeometry = ["pdf", "png", "jpeg"].includes(result.document.file_type);
  const src = pageImageUrl ? pageImageUrl(page) : images[page];

  useEffect(() => {
    if (selectedField?.evidence?.page) setPage(selectedField.evidence.page);
  }, [selectedField?.evidence?.page]);

  useEffect(() => {
    if (!hasGeometry || pageImageUrl || !documentId || images[page]) return;
    let alive = true;
    setImageError(null); // a failure on another page says nothing about this one
    api
      .pageImage(documentId, page)
      .then((url) => {
        urls.current.push(url);
        if (alive) setImages((m) => ({ ...m, [page]: url }));
      })
      .catch(() => alive && setImageError("Preview not available for this page."));
    return () => {
      alive = false;
    };
  }, [documentId, pageImageUrl, page, hasGeometry, images]);

  // Revoke blob URLs only when the viewer goes away.
  useEffect(() => () => urls.current.forEach((u) => URL.revokeObjectURL(u)), []);

  // Bring the selected box into view inside the preview (never scrolls the page itself).
  useEffect(() => {
    const container = scroller.current;
    const box = container?.querySelector<HTMLElement>('[data-active="true"]');
    if (!container || !box) return;
    const c = container.getBoundingClientRect();
    const b = box.getBoundingClientRect();
    if (b.top < c.top || b.bottom > c.bottom) container.scrollTop += b.top - c.top - (c.height - b.height) / 2;
  }, [selected, page, src]);

  const info = pages.find((p) => p.number === page);
  const boxes = useMemo(
    () =>
      result.fields.filter(
        (f): f is FieldResult & { evidence: { bbox: [number, number, number, number]; page: number } } =>
          !!f.evidence?.bbox && f.evidence.page === page && f.status === "extracted",
      ),
    [result.fields, page],
  );

  return (
    <div className="card flex h-full flex-col overflow-hidden">
      <div className="flex items-center justify-between border-b border-slate-200 px-4 py-2 text-sm">
        <span className="font-medium text-slate-700">
          Document · {result.document.file_type.toUpperCase()}
          {result.document.ocr_used && <span className="pill ml-2 bg-violet-50 text-violet-700">OCR</span>}
        </span>
        {pages.length > 1 && (
          <div className="flex items-center gap-1">
            <button className="btn-secondary px-2 py-1" disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label="Previous page">
              ‹
            </button>
            <span className="tabular-nums text-slate-600">
              {page} / {pages.length}
            </span>
            <button
              className="btn-secondary px-2 py-1"
              disabled={page >= pages.length}
              onClick={() => setPage(page + 1)}
              aria-label="Next page"
            >
              ›
            </button>
          </div>
        )}
      </div>
      <div ref={scroller} className="relative flex-1 overflow-auto bg-slate-100 p-3">
        {hasGeometry ? (
          src && info?.width && info?.height ? (
            <div className="relative mx-auto max-w-full bg-white shadow" data-testid="page-preview">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={src}
                alt={`Page ${page} of the document`}
                className="block w-full select-none"
                draggable={false}
                data-testid="page-image"
              />
              {boxes.map((f) => {
                const [x0, y0, x1, y1] = f.evidence.bbox;
                const active = f.path === selected;
                return (
                  <button
                    key={f.path}
                    type="button"
                    title={`${f.path}: ${String(f.value)}`}
                    aria-label={`Evidence for ${f.path}: ${String(f.value)}`}
                    aria-pressed={active}
                    tabIndex={focusableBoxes ? undefined : -1}
                    data-testid="evidence-box"
                    data-field={f.path}
                    data-active={active}
                    onClick={() => onSelect(f.path)}
                    className={`absolute rounded-sm border-2 transition ${
                      active
                        ? "z-10 border-brand-600 bg-brand-500/25 ring-4 ring-brand-500/30"
                        : "border-amber-400/70 bg-amber-300/15 hover:bg-amber-300/30"
                    }`}
                    style={{
                      left: `${(x0 / info.width!) * 100}%`,
                      top: `${(y0 / info.height!) * 100}%`,
                      width: `${((x1 - x0) / info.width!) * 100}%`,
                      height: `${((y1 - y0) / info.height!) * 100}%`,
                    }}
                  />
                );
              })}
            </div>
          ) : (
            <p className="p-6 text-center text-sm text-slate-500">{imageError ?? "Loading preview…"}</p>
          )
        ) : (
          <TextPreview text={info?.text ?? ""} highlight={selectedField?.evidence?.text ?? null} />
        )}
      </div>
      {hasGeometry && (
        <p className="border-t border-slate-200 px-4 py-2 text-xs text-slate-500">
          Boxes mark the evidence for each extracted value. Click a box or a field to link them.
        </p>
      )}
    </div>
  );
}

function TextPreview({ text, highlight }: { text: string; highlight: string | null }) {
  const lines = text.split("\n");
  return (
    <pre className="mx-auto max-w-3xl rounded bg-white p-4 font-mono text-xs leading-relaxed whitespace-pre-wrap text-slate-800 shadow">
      {lines.map((line, i) => {
        const hit = highlight && line.trim() && (line.includes(highlight) || highlight.includes(line.trim()));
        return (
          <span key={i} className={hit ? "bg-amber-200" : undefined}>
            {line}
            {"\n"}
          </span>
        );
      })}
    </pre>
  );
}
