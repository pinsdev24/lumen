"use client";

import type { PDFDocumentProxy } from "pdfjs-dist";
import { useEffect, useRef, useState } from "react";

export type Highlight = { page: number; x0: number; top: number; x1: number; bottom: number };

type Props = {
  url: string;
  page: number;
  onPageChange: (page: number) => void;
  highlights: Highlight[];
};

/** One PDF page at a time, drawn by pdf.js on a canvas, with the cited passage's
 * regions overlaid. Boxes come from the parser in PDF points from the top-left corner,
 * so they only need the same scale as the canvas. */
export function PdfViewer({ url, page, onPageChange, highlights }: Props) {
  const frameRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const firstMarkRef = useRef<HTMLDivElement>(null);
  const [doc, setDoc] = useState<PDFDocumentProxy | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [width, setWidth] = useState(0);
  const [pageWidth, setPageWidth] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    let destroy: (() => Promise<void>) | null = null;
    (async () => {
      const pdfjs = await import("pdfjs-dist");
      pdfjs.GlobalWorkerOptions.workerSrc = new URL(
        "pdfjs-dist/build/pdf.worker.min.mjs",
        import.meta.url,
      ).toString();
      const task = pdfjs.getDocument({ url });
      destroy = () => task.destroy();
      if (cancelled) return destroy();
      const loaded = await task.promise;
      if (!cancelled) setDoc(loaded);
    })().catch((e: unknown) => {
      if (!cancelled) setError(e instanceof Error ? e.message : "Could not open the PDF.");
    });
    return () => {
      cancelled = true;
      void destroy?.();
    };
  }, [url]);

  useEffect(() => {
    const frame = frameRef.current;
    if (!frame) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    observer.observe(frame);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!doc || !canvas || width === 0) return;
    let task: { cancel: () => void; promise: Promise<void> } | null = null;
    let cancelled = false;
    (async () => {
      const pdfPage = await doc.getPage(Math.min(Math.max(page, 1), doc.numPages));
      if (cancelled) return;
      const base = pdfPage.getViewport({ scale: 1 });
      const ratio = window.devicePixelRatio || 1;
      const viewport = pdfPage.getViewport({ scale: (width / base.width) * ratio });
      canvas.width = Math.floor(viewport.width);
      canvas.height = Math.floor(viewport.height);
      canvas.style.width = `${width}px`;
      canvas.style.height = `${Math.floor(viewport.height / ratio)}px`;
      task = pdfPage.render({ canvas, viewport });
      await task.promise;
      if (!cancelled) setPageWidth(base.width);
    })().catch(() => undefined); // a cancelled render rejects; the next one replaces it
    return () => {
      cancelled = true;
      task?.cancel();
    };
  }, [doc, page, width]);

  const marks = highlights.filter((h) => h.page === page);
  const scale = pageWidth ? width / pageWidth : 0;

  useEffect(() => {
    firstMarkRef.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [highlights, page, scale]);

  const pages = doc?.numPages ?? 0;
  return (
    <div className="flex h-full flex-col overflow-hidden rounded-xl border border-border bg-background">
      <div className="flex items-center gap-2 border-b border-border px-3 py-2 text-sm">
        <button
          type="button"
          onClick={() => onPageChange(page - 1)}
          disabled={page <= 1}
          className="rounded px-2 py-0.5 hover:bg-border disabled:opacity-30"
          aria-label="Previous page"
        >
          ‹
        </button>
        <span className="tabular-nums text-muted">
          Page {page}
          {pages ? ` of ${pages}` : ""}
        </span>
        <button
          type="button"
          onClick={() => onPageChange(page + 1)}
          disabled={!pages || page >= pages}
          className="rounded px-2 py-0.5 hover:bg-border disabled:opacity-30"
          aria-label="Next page"
        >
          ›
        </button>
        {marks.length > 0 && (
          <span className="ml-auto text-xs text-accent">cited passage highlighted</span>
        )}
      </div>
      <div className="min-h-0 flex-1 overflow-auto bg-stone-200/60 p-3 dark:bg-stone-900">
        <div ref={frameRef} className="relative mx-auto w-full bg-white shadow-sm">
          {error ? (
            <p className="p-6 text-sm text-red-600">{error}</p>
          ) : (
            <canvas ref={canvasRef} className="block" />
          )}
          {scale > 0 &&
            marks.map((h, i) => (
              <div
                key={`${h.x0}-${h.top}-${i}`}
                ref={i === 0 ? firstMarkRef : undefined}
                className="pointer-events-none absolute rounded-sm bg-amber-300/40 ring-1 ring-amber-500/70"
                style={{
                  left: h.x0 * scale - 2,
                  top: h.top * scale - 2,
                  width: (h.x1 - h.x0) * scale + 4,
                  height: (h.bottom - h.top) * scale + 4,
                }}
              />
            ))}
        </div>
      </div>
    </div>
  );
}
