import { readFileSync } from "node:fs";
import { join } from "node:path";
import { DEMO } from "./config";
import type { Snapshot } from "./snapshot";

/** The document pages to prerender. The static demo needs one page per recorded
 * document. The server build renders documents on request; it returns one placeholder
 * because Cache Components refuse an empty list, and nothing links to it. */
export function documentParams(): { id: string }[] {
  if (!DEMO) return [{ id: "_" }];
  const file = join(process.cwd(), "public", "demo", "snapshot.json");
  const snapshot = JSON.parse(readFileSync(file, "utf-8")) as Snapshot;
  return snapshot.documents.map((d) => ({ id: d.id }));
}
