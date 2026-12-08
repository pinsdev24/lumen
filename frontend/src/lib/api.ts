export const GRAPHQL_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/graphql";
export const API_BASE = GRAPHQL_URL.replace(/\/graphql\/?$/, "");

export type UploadResult = { document_id: string; run_id: string; duplicate: boolean };

export async function uploadDocument(file: File): Promise<UploadResult> {
  const body = new FormData();
  body.append("file", file);
  const response = await fetch(`${API_BASE}/api/documents`, { method: "POST", body });
  if (!response.ok) {
    const detail = await response.json().then((b) => b.detail, () => response.statusText);
    throw new Error(typeof detail === "string" ? detail : "Upload failed");
  }
  return response.json();
}
