import { DocumentList } from "@/features/documents/DocumentList";
import { SystemStatus } from "@/features/system-status/SystemStatus";
import { UploadDropzone } from "@/features/upload/UploadDropzone";

export default function Home() {
  return (
    <main className="mx-auto w-full max-w-4xl space-y-8 px-6 py-12">
      <header>
        <h1 className="text-3xl font-semibold tracking-tight">Lumen</h1>
        <p className="mt-2 text-muted">
          A glass-box RAG engine: vector RAG and GraphRAG side by side, every stage visible live.
        </p>
      </header>
      <UploadDropzone />
      <DocumentList />
      <SystemStatus />
    </main>
  );
}
