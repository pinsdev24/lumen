import type { CodegenConfig } from "@graphql-codegen/cli";

// Types come from the schema the backend exports (../schema.graphql), so the
// frontend never drifts from the API. Run `npm run codegen` after a schema change.
const config: CodegenConfig = {
  schema: "../schema.graphql",
  documents: ["src/**/*.{ts,tsx}", "!src/graphql/generated/**"],
  ignoreNoDocuments: true,
  generates: {
    "src/graphql/generated/": {
      preset: "client",
      // Components read fragment fields directly; types still come from the schema.
      presetConfig: { fragmentMasking: false },
      config: {
        useTypeImports: true,
        enumsAsTypes: true,
        scalars: { DateTime: "string", JSON: "Record<string, unknown>" },
      },
    },
  },
};

export default config;
