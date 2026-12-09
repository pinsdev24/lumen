import type { NextConfig } from "next";

const turbopack: NextConfig["turbopack"] = {
  rules: {
    "*.css": {
      loaders: ["@tailwindcss/turbopack"],
      as: "*.css",
    },
  },
};

// NEXT_PUBLIC_DEMO=1 builds the static recorded demo: plain files that answer from
// public/demo/snapshot.json, served under NEXT_PUBLIC_BASE_PATH (such as /lumen).
// Static export does not support Cache Components or partial prefetching yet. Trailing
// slashes make each page a folder with an index.html (documents/<id>/index.html), which
// static hosts such as GitHub Pages serve without a redirect.
const demo: NextConfig = {
  output: "export",
  basePath: process.env.NEXT_PUBLIC_BASE_PATH || undefined,
  trailingSlash: true,
  images: { unoptimized: true },
  turbopack,
};

const server: NextConfig = {
  // Standalone output keeps the Docker image small (see Dockerfile).
  output: "standalone",
  cacheComponents: true,
  partialPrefetching: true,
  turbopack,
};

export default process.env.NEXT_PUBLIC_DEMO === "1" ? demo : server;
