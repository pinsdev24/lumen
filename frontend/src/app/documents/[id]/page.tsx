import { Suspense } from "react";
import { SkeletonLines } from "@/components/ui/Section";
import { DocumentView } from "@/features/documents/DocumentView";
import { documentParams } from "@/lib/demo/params";

export function generateStaticParams() {
  return documentParams();
}

export default function DocumentPage({ params }: { params: Promise<{ id: string }> }) {
  return (
    <main className="mx-auto w-full max-w-7xl px-6 pt-8 pb-20">
      <Suspense fallback={<SkeletonLines lines={2} />}>
        <DocumentView params={params} />
      </Suspense>
    </main>
  );
}
