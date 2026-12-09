import { BASE_PATH, DEMO } from "./demo/config";

export const GRAPHQL_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/graphql";
export const API_BASE = GRAPHQL_URL.replace(/\/graphql\/?$/, "");

/** The original PDF of a document: from the API, or the copy shipped with the demo. */
export function documentFileUrl(documentId: string): string {
  return DEMO ? `${BASE_PATH}/demo/files/${documentId}.pdf` : `${API_BASE}/api/documents/${documentId}/file`;
}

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
