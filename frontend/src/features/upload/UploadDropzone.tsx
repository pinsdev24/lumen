"use client";

import { useRouter } from "next/navigation";
import { useRef, useState, type DragEvent } from "react";
import { cx } from "@/components/ui/cx";
import { Upload } from "@/components/ui/icons";
import { uploadDocument } from "@/lib/api";

/** Drop or pick a PDF; it is uploaded over REST and the page opens on the live pipeline. */
export function UploadDropzone() {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function send(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const result = await uploadDocument(file);
      router.push(`/documents/${result.document_id}?run=${result.run_id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed");
      setBusy(false);
    }
  }

  function onDrop(event: DragEvent<HTMLLabelElement>) {
    event.preventDefault();
    setDragging(false);
    void send(event.dataTransfer.files[0]);
  }

  return (
    <div>
      <label
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={cx(
          "group relative flex cursor-pointer items-center gap-4 rounded-2xl bg-surface px-5 py-5 shadow-card",
          "transition-[box-shadow,transform,background-color] duration-200 ease-out",
          "has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-accent/50",
          dragging ? "scale-[1.01] bg-accent/5 ring-1 ring-accent/60" : "hover:shadow-raised",
          busy && "pointer-events-none",
        )}
      >
        <input
          ref={input}
          type="file"
          accept="application/pdf"
          className="sr-only"
          disabled={busy}
          onChange={(e) => void send(e.target.files?.[0])}
        />
        <span
          className={cx(
            "flex h-10 w-10 shrink-0 items-center justify-center rounded-xl transition-colors duration-200",
            dragging ? "bg-accent text-accent-contrast" : "bg-subtle text-muted group-hover:text-foreground",
          )}
        >
          {busy ? (
            <span className="h-4 w-4 animate-spin rounded-full border-[1.5px] border-current border-t-transparent" />
          ) : (
            <Upload className={cx("transition-transform duration-200", dragging && "-translate-y-0.5")} />
          )}
        </span>
        <span className="min-w-0">
          <span className="block text-[14px] font-medium">
            {busy ? "Uploading…" : dragging ? "Release to upload" : "Drop a PDF to begin"}
          </span>
          <span className="block text-[13px] text-muted">
            Parsed, chunked, embedded and indexed while you watch.
          </span>
        </span>
        <span className="ml-auto hidden rounded-lg px-2.5 py-1 text-[13px] font-medium text-muted shadow-card transition-colors group-hover:text-foreground sm:inline">
          Browse
        </span>
      </label>
      {error && <p className="mt-2 text-[13px] text-danger">{error}</p>}
    </div>
  );
}
