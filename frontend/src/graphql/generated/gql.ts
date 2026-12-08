/* eslint-disable */
import * as types from './graphql';
import type { TypedDocumentNode as DocumentNode } from '@graphql-typed-document-node/core';

/**
 * Map of all GraphQL operations in the project.
 *
 * This map has several performance disadvantages:
 * 1. It is not tree-shakeable, so it will include all operations in the project.
 * 2. It is not minifiable, so the string of a GraphQL query will be multiple times inside the bundle.
 * 3. It does not support dead code elimination, so it will add unused operations.
 *
 * Therefore it is highly recommended to use the babel or swc plugin for production.
 * Learn more about it here: https://the-guild.dev/graphql/codegen/plugins/presets/preset-client#reducing-bundle-size
 */
type Documents = {
    "\n  query DocumentChunks($id: ID!, $strategy: ChunkStrategy!, $limit: Int!, $offset: Int!) {\n    document(id: $id) {\n      id\n      structureCount: chunkCount(strategy: STRUCTURE)\n      fixedCount: chunkCount(strategy: FIXED)\n      chunks(strategy: $strategy, limit: $limit, offset: $offset) {\n        id\n        ordinal\n        text\n        headingPath\n        pageStart\n        pageEnd\n        tokenCount\n        hasEmbedding\n      }\n    }\n  }\n": typeof types.DocumentChunksDocument,
    "\n  query Documents {\n    documents(limit: 20) {\n      id\n      filename\n      status\n      pageCount\n      createdAt\n    }\n  }\n": typeof types.DocumentsDocument,
    "\n  query DocumentOverview($id: ID!) {\n    document(id: $id) {\n      id\n      filename\n      status\n      pageCount\n      runs {\n        id\n        status\n        createdAt\n      }\n    }\n  }\n": typeof types.DocumentOverviewDocument,
    "\n  mutation ReprocessDocument($id: ID!) {\n    reprocessDocument(id: $id) {\n      id\n    }\n  }\n": typeof types.ReprocessDocumentDocument,
    "\n  subscription RunEvents($runId: ID!) {\n    runEvents(runId: $runId) {\n      stage\n      kind\n      progress\n      message\n      data\n      at\n    }\n  }\n": typeof types.RunEventsDocument,
    "\n  query RunReplay($runId: ID!) {\n    run(id: $runId) {\n      id\n      status\n      events {\n        stage\n        kind\n        progress\n        message\n        data\n        at\n      }\n    }\n  }\n": typeof types.RunReplayDocument,
    "\n  query Health {\n    health {\n      status\n      version\n      demoMode\n      services {\n        name\n        ok\n        latencyMs\n        detail\n      }\n    }\n  }\n": typeof types.HealthDocument,
};
const documents: Documents = {
    "\n  query DocumentChunks($id: ID!, $strategy: ChunkStrategy!, $limit: Int!, $offset: Int!) {\n    document(id: $id) {\n      id\n      structureCount: chunkCount(strategy: STRUCTURE)\n      fixedCount: chunkCount(strategy: FIXED)\n      chunks(strategy: $strategy, limit: $limit, offset: $offset) {\n        id\n        ordinal\n        text\n        headingPath\n        pageStart\n        pageEnd\n        tokenCount\n        hasEmbedding\n      }\n    }\n  }\n": types.DocumentChunksDocument,
    "\n  query Documents {\n    documents(limit: 20) {\n      id\n      filename\n      status\n      pageCount\n      createdAt\n    }\n  }\n": types.DocumentsDocument,
    "\n  query DocumentOverview($id: ID!) {\n    document(id: $id) {\n      id\n      filename\n      status\n      pageCount\n      runs {\n        id\n        status\n        createdAt\n      }\n    }\n  }\n": types.DocumentOverviewDocument,
    "\n  mutation ReprocessDocument($id: ID!) {\n    reprocessDocument(id: $id) {\n      id\n    }\n  }\n": types.ReprocessDocumentDocument,
    "\n  subscription RunEvents($runId: ID!) {\n    runEvents(runId: $runId) {\n      stage\n      kind\n      progress\n      message\n      data\n      at\n    }\n  }\n": types.RunEventsDocument,
    "\n  query RunReplay($runId: ID!) {\n    run(id: $runId) {\n      id\n      status\n      events {\n        stage\n        kind\n        progress\n        message\n        data\n        at\n      }\n    }\n  }\n": types.RunReplayDocument,
    "\n  query Health {\n    health {\n      status\n      version\n      demoMode\n      services {\n        name\n        ok\n        latencyMs\n        detail\n      }\n    }\n  }\n": types.HealthDocument,
};

/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 *
 *
 * @example
 * ```ts
 * const query = graphql(`query GetUser($id: ID!) { user(id: $id) { name } }`);
 * ```
 *
 * The query argument is unknown!
 * Please regenerate the types.
 */
export function graphql(source: string): unknown;

/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 */
export function graphql(source: "\n  query DocumentChunks($id: ID!, $strategy: ChunkStrategy!, $limit: Int!, $offset: Int!) {\n    document(id: $id) {\n      id\n      structureCount: chunkCount(strategy: STRUCTURE)\n      fixedCount: chunkCount(strategy: FIXED)\n      chunks(strategy: $strategy, limit: $limit, offset: $offset) {\n        id\n        ordinal\n        text\n        headingPath\n        pageStart\n        pageEnd\n        tokenCount\n        hasEmbedding\n      }\n    }\n  }\n"): (typeof documents)["\n  query DocumentChunks($id: ID!, $strategy: ChunkStrategy!, $limit: Int!, $offset: Int!) {\n    document(id: $id) {\n      id\n      structureCount: chunkCount(strategy: STRUCTURE)\n      fixedCount: chunkCount(strategy: FIXED)\n      chunks(strategy: $strategy, limit: $limit, offset: $offset) {\n        id\n        ordinal\n        text\n        headingPath\n        pageStart\n        pageEnd\n        tokenCount\n        hasEmbedding\n      }\n    }\n  }\n"];
/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 */
export function graphql(source: "\n  query Documents {\n    documents(limit: 20) {\n      id\n      filename\n      status\n      pageCount\n      createdAt\n    }\n  }\n"): (typeof documents)["\n  query Documents {\n    documents(limit: 20) {\n      id\n      filename\n      status\n      pageCount\n      createdAt\n    }\n  }\n"];
/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 */
export function graphql(source: "\n  query DocumentOverview($id: ID!) {\n    document(id: $id) {\n      id\n      filename\n      status\n      pageCount\n      runs {\n        id\n        status\n        createdAt\n      }\n    }\n  }\n"): (typeof documents)["\n  query DocumentOverview($id: ID!) {\n    document(id: $id) {\n      id\n      filename\n      status\n      pageCount\n      runs {\n        id\n        status\n        createdAt\n      }\n    }\n  }\n"];
/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 */
export function graphql(source: "\n  mutation ReprocessDocument($id: ID!) {\n    reprocessDocument(id: $id) {\n      id\n    }\n  }\n"): (typeof documents)["\n  mutation ReprocessDocument($id: ID!) {\n    reprocessDocument(id: $id) {\n      id\n    }\n  }\n"];
/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 */
export function graphql(source: "\n  subscription RunEvents($runId: ID!) {\n    runEvents(runId: $runId) {\n      stage\n      kind\n      progress\n      message\n      data\n      at\n    }\n  }\n"): (typeof documents)["\n  subscription RunEvents($runId: ID!) {\n    runEvents(runId: $runId) {\n      stage\n      kind\n      progress\n      message\n      data\n      at\n    }\n  }\n"];
/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 */
export function graphql(source: "\n  query RunReplay($runId: ID!) {\n    run(id: $runId) {\n      id\n      status\n      events {\n        stage\n        kind\n        progress\n        message\n        data\n        at\n      }\n    }\n  }\n"): (typeof documents)["\n  query RunReplay($runId: ID!) {\n    run(id: $runId) {\n      id\n      status\n      events {\n        stage\n        kind\n        progress\n        message\n        data\n        at\n      }\n    }\n  }\n"];
/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 */
export function graphql(source: "\n  query Health {\n    health {\n      status\n      version\n      demoMode\n      services {\n        name\n        ok\n        latencyMs\n        detail\n      }\n    }\n  }\n"): (typeof documents)["\n  query Health {\n    health {\n      status\n      version\n      demoMode\n      services {\n        name\n        ok\n        latencyMs\n        detail\n      }\n    }\n  }\n"];

export function graphql(source: string) {
  return (documents as any)[source] ?? {};
}

export type DocumentType<TDocumentNode extends DocumentNode<any, any>> = TDocumentNode extends DocumentNode<  infer TType,  any>  ? TType  : never;