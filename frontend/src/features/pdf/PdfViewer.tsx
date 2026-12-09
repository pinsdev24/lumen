"use client";

import type { PDFDocumentProxy } from "pdfjs-dist";
import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight } from "@/components/ui/icons";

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
  const nav =
    "flex h-6 w-6 items-center justify-center rounded-md text-muted transition-colors hover:bg-subtle hover:text-foreground active:scale-90 disabled:pointer-events-none disabled:opacity-30";
  return (
    <div className="flex h-full flex-col overflow-hidden rounded-2xl bg-surface shadow-card">
      <div className="flex h-10 items-center gap-1 border-b border-border px-2 text-[13px]">
        <button type="button" onClick={() => onPageChange(page - 1)} disabled={page <= 1} className={nav} aria-label="Previous page">
          <ChevronLeft className="h-3.5 w-3.5" />
        </button>
        <span className="min-w-[3.5rem] text-center font-mono text-xs tabular-nums text-muted">
          {page}
          <span className="text-faint"> / {pages || "–"}</span>
        </span>
        <button
          type="button"
          onClick={() => onPageChange(page + 1)}
          disabled={!pages || page >= pages}
          className={nav}
          aria-label="Next page"
        >
          <ChevronRight className="h-3.5 w-3.5" />
        </button>
        {marks.length > 0 && (
          <span key={`${page}-${marks.length}`} className="ml-auto flex animate-fade items-center gap-1.5 pr-1.5 text-xs text-muted">
            <span className="h-2 w-2 rounded-[3px] bg-[var(--highlight)] ring-1 ring-warning/50" />
            Cited passage
          </span>
        )}
      </div>
      <div className="min-h-0 flex-1 overflow-auto bg-subtle/70 p-4">
        <div
          ref={frameRef}
          className="relative mx-auto w-full overflow-hidden rounded-[3px] bg-white shadow-[0_0_0_1px_rgb(0_0_0/0.04),0_2px_8px_-2px_rgb(0_0_0/0.12)]"
        >
          {error ? (
            <p className="p-6 text-[13px] text-danger">{error}</p>
          ) : (
            <canvas ref={canvasRef} className="block" />
          )}
          {scale > 0 &&
            marks.map((h, i) => (
              <div
                key={`${h.x0}-${h.top}-${i}`}
                ref={i === 0 ? firstMarkRef : undefined}
                className="pointer-events-none absolute animate-fade rounded-[2px] bg-[var(--highlight)] mix-blend-multiply"
                style={{
                  left: h.x0 * scale - 2,
                  top: h.top * scale - 1,
                  width: (h.x1 - h.x0) * scale + 4,
                  height: (h.bottom - h.top) * scale + 2,
                  animationDelay: `${i * 40}ms`,
                }}
              />
            ))}
        </div>
      </div>
    </div>
  );
}
