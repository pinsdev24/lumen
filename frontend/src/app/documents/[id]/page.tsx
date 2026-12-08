import { Suspense } from "react";
import { DocumentView } from "@/features/documents/DocumentView";

export default function DocumentPage({ params }: { params: Promise<{ id: string }> }) {
  return (
    <main className="mx-auto w-full max-w-7xl px-6 py-10">
      <Suspense fallback={<p className="text-muted">Loading…</p>}>
        <DocumentView params={params} />
      </Suspense>
    </main>
  );
}
