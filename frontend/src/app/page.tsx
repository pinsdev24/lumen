import { DocumentList } from "@/features/documents/DocumentList";
import { UploadDropzone } from "@/features/upload/UploadDropzone";
import { DEMO } from "@/lib/demo/config";

const PILLARS = [
  { title: "Vector RAG", body: "Hybrid dense and keyword search, fused and reranked." },
  { title: "GraphRAG", body: "Entities, relations and communities, searched locally or globally." },
  { title: "Glass box", body: "Every stage streams live, every answer shows its sources." },
];

export default function Home() {
  return (
    <main className="mx-auto w-full max-w-3xl px-6 pt-16 pb-24">
      <header className="animate-enter">
        <h1 className="text-[32px] leading-tight font-semibold tracking-[-0.025em]">
          See how an answer is made.
        </h1>
        <p className="mt-3 max-w-xl text-[15px] leading-relaxed text-muted">
          Lumen runs vector RAG and GraphRAG side by side on your PDFs, routes each question to the
          strategy that fits, and shows every step on the way.
          {DEMO && " Open a sample document below to replay its pipeline, graph and answers."}
        </p>
        <dl className="mt-8 grid gap-6 border-t border-border pt-6 sm:grid-cols-3">
          {PILLARS.map((p) => (
            <div key={p.title}>
              <dt className="text-[13px] font-medium">{p.title}</dt>
              <dd className="mt-1 text-[13px] leading-relaxed text-muted">{p.body}</dd>
            </div>
          ))}
        </dl>
      </header>
      <div className="mt-12 space-y-10 animate-enter [animation-delay:80ms]">
        {!DEMO && <UploadDropzone />}
        <DocumentList />
      </div>
    </main>
  );
}
