import { Suspense } from "react";
import { SkeletonLines } from "@/components/ui/Section";
import { DocumentView } from "@/features/documents/DocumentView";

export default function DocumentPage({ params }: { params: Promise<{ id: string }> }) {
  return (
    <main className="mx-auto w-full max-w-7xl px-6 pt-8 pb-20">
      <Suspense fallback={<SkeletonLines lines={2} />}>
        <DocumentView params={params} />
      </Suspense>
    </main>
  );
}
