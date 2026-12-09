/** The static demo build (NEXT_PUBLIC_DEMO=1): no API and no model. Every answer, graph
 * and pipeline run comes from a recorded snapshot (docs/adr/0013-static-recorded-demo.md). */
export const DEMO = process.env.NEXT_PUBLIC_DEMO === "1";

/** Where the static build is served, such as "/lumen". Next prefixes routes and assets
 * itself; files fetched by hand (the snapshot, the PDFs) need it too. */
export const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH ?? "";

export const REPO_URL = "https://github.com/pinsdev24/lumen";
