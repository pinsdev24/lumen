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
    "\n  fragment QuestionFields on Question {\n    id\n    text\n    strategy\n    mode\n    comparisonId\n    route {\n      requested\n      mode\n      questionType\n      method\n      reason\n      error\n      downgraded\n      signals {\n        entities\n        themeTerms\n        multiHopTerms\n      }\n    }\n    status\n    answer\n    error\n    provider\n    model\n    reranker\n    rerankerError\n    retrievalParams\n    createdAt\n    citations {\n      n\n      chunkId\n    }\n    invalidCitations\n    candidates {\n      chunkId\n      ordinal\n      text\n      headingPath\n      pageStart\n      pageEnd\n      bboxes\n      denseRank\n      denseScore\n      keywordRank\n      keywordScore\n      fusedRank\n      fusedScore\n      rerankRank\n      rerankScore\n      selected\n      vectorRank\n      graphRank\n      passageNumber\n    }\n    timings {\n      step\n      ms\n    }\n    usage {\n      inputTokens\n      outputTokens\n    }\n    answerPath {\n      notes\n      entities {\n        id\n        name\n        type\n        description\n        score\n        seed\n      }\n      relations {\n        id\n        sourceId\n        targetId\n        description\n        weight\n      }\n      communities {\n        id\n        title\n        level\n        summary\n        relevance\n        points\n      }\n    }\n  }\n": typeof types.QuestionFieldsFragmentDoc,
    "\n  query QuestionDetail($id: ID!) {\n    question(id: $id) {\n      ...QuestionFields\n    }\n  }\n": typeof types.QuestionDetailDocument,
    "\n  subscription QuestionEvents($questionId: ID!) {\n    questionEvents(questionId: $questionId) {\n      kind\n      message\n      text\n      question {\n        ...QuestionFields\n      }\n    }\n  }\n": typeof types.QuestionEventsDocument,
    "\n  mutation AskQuestion(\n    $documentId: ID!\n    $question: String!\n    $strategy: ChunkStrategy!\n    $mode: AnswerMode!\n  ) {\n    askQuestion(documentId: $documentId, question: $question, strategy: $strategy, mode: $mode) {\n      id\n      text\n      status\n      createdAt\n    }\n  }\n": typeof types.AskQuestionDocument,
    "\n  query QuestionHistory($documentId: ID!) {\n    document(id: $documentId) {\n      id\n      questions(limit: 20) {\n        id\n        text\n        mode\n        comparisonId\n        route {\n          requested\n        }\n        status\n        createdAt\n      }\n    }\n  }\n": typeof types.QuestionHistoryDocument,
    "\n  query DocumentChunks($id: ID!, $strategy: ChunkStrategy!, $limit: Int!, $offset: Int!) {\n    document(id: $id) {\n      id\n      structureCount: chunkCount(strategy: STRUCTURE)\n      fixedCount: chunkCount(strategy: FIXED)\n      chunks(strategy: $strategy, limit: $limit, offset: $offset) {\n        id\n        ordinal\n        text\n        headingPath\n        pageStart\n        pageEnd\n        tokenCount\n        hasEmbedding\n      }\n    }\n  }\n": typeof types.DocumentChunksDocument,
    "\n  mutation CompareQuestion(\n    $documentId: ID!\n    $question: String!\n    $modes: [AnswerMode!]!\n    $strategy: ChunkStrategy!\n  ) {\n    compareQuestion(documentId: $documentId, question: $question, modes: $modes, strategy: $strategy) {\n      id\n      questions {\n        id\n      }\n    }\n  }\n": typeof types.CompareQuestionDocument,
    "\n  query ComparisonDetail($id: ID!) {\n    comparison(id: $id) {\n      id\n      questions {\n        id\n        text\n        mode\n        route {\n          requested\n        }\n      }\n    }\n  }\n": typeof types.ComparisonDetailDocument,
    "\n  query Documents {\n    documents(limit: 20) {\n      id\n      filename\n      status\n      pageCount\n      createdAt\n    }\n  }\n": typeof types.DocumentsDocument,
    "\n  query DocumentOverview($id: ID!) {\n    document(id: $id) {\n      id\n      filename\n      status\n      graphStatus\n      pageCount\n      runs {\n        id\n        status\n        createdAt\n      }\n    }\n  }\n": typeof types.DocumentOverviewDocument,
    "\n  mutation ReprocessDocument($id: ID!) {\n    reprocessDocument(id: $id) {\n      id\n    }\n  }\n": typeof types.ReprocessDocumentDocument,
    "\n  query DocumentGraph($id: ID!) {\n    document(id: $id) {\n      id\n      graphStatus\n      graph {\n        entities {\n          id\n          name\n          type\n          mentions\n          degree\n          communityIds\n        }\n        relations {\n          id\n          sourceId\n          targetId\n          weight\n          description\n        }\n        communities {\n          id\n          level\n          title\n          summary\n          rating\n          size\n          parentId\n          entityIds\n          findings {\n            summary\n            explanation\n          }\n        }\n      }\n    }\n  }\n": typeof types.DocumentGraphDocument,
    "\n  query EntityDetail($id: ID!) {\n    entity(id: $id) {\n      id\n      name\n      type\n      description\n      aliases\n      mentions\n      relations {\n        direction\n        relation {\n          id\n          description\n          weight\n        }\n        other {\n          id\n          name\n          type\n        }\n      }\n      sourceChunks {\n        id\n        pageStart\n        headingPath\n        text\n      }\n    }\n  }\n": typeof types.EntityDetailDocument,
    "\n  subscription RunEvents($runId: ID!) {\n    runEvents(runId: $runId) {\n      stage\n      kind\n      progress\n      message\n      data\n      at\n    }\n  }\n": typeof types.RunEventsDocument,
    "\n  query RunReplay($runId: ID!) {\n    run(id: $runId) {\n      id\n      status\n      events {\n        stage\n        kind\n        progress\n        message\n        data\n        at\n      }\n    }\n  }\n": typeof types.RunReplayDocument,
    "\n  query Health {\n    health {\n      status\n      version\n      demoMode\n      services {\n        name\n        ok\n        latencyMs\n        detail\n      }\n    }\n  }\n": typeof types.HealthDocument,
};
const documents: Documents = {
    "\n  fragment QuestionFields on Question {\n    id\n    text\n    strategy\n    mode\n    comparisonId\n    route {\n      requested\n      mode\n      questionType\n      method\n      reason\n      error\n      downgraded\n      signals {\n        entities\n        themeTerms\n        multiHopTerms\n      }\n    }\n    status\n    answer\n    error\n    provider\n    model\n    reranker\n    rerankerError\n    retrievalParams\n    createdAt\n    citations {\n      n\n      chunkId\n    }\n    invalidCitations\n    candidates {\n      chunkId\n      ordinal\n      text\n      headingPath\n      pageStart\n      pageEnd\n      bboxes\n      denseRank\n      denseScore\n      keywordRank\n      keywordScore\n      fusedRank\n      fusedScore\n      rerankRank\n      rerankScore\n      selected\n      vectorRank\n      graphRank\n      passageNumber\n    }\n    timings {\n      step\n      ms\n    }\n    usage {\n      inputTokens\n      outputTokens\n    }\n    answerPath {\n      notes\n      entities {\n        id\n        name\n        type\n        description\n        score\n        seed\n      }\n      relations {\n        id\n        sourceId\n        targetId\n        description\n        weight\n      }\n      communities {\n        id\n        title\n        level\n        summary\n        relevance\n        points\n      }\n    }\n  }\n": types.QuestionFieldsFragmentDoc,
    "\n  query QuestionDetail($id: ID!) {\n    question(id: $id) {\n      ...QuestionFields\n    }\n  }\n": types.QuestionDetailDocument,
    "\n  subscription QuestionEvents($questionId: ID!) {\n    questionEvents(questionId: $questionId) {\n      kind\n      message\n      text\n      question {\n        ...QuestionFields\n      }\n    }\n  }\n": types.QuestionEventsDocument,
    "\n  mutation AskQuestion(\n    $documentId: ID!\n    $question: String!\n    $strategy: ChunkStrategy!\n    $mode: AnswerMode!\n  ) {\n    askQuestion(documentId: $documentId, question: $question, strategy: $strategy, mode: $mode) {\n      id\n      text\n      status\n      createdAt\n    }\n  }\n": types.AskQuestionDocument,
    "\n  query QuestionHistory($documentId: ID!) {\n    document(id: $documentId) {\n      id\n      questions(limit: 20) {\n        id\n        text\n        mode\n        comparisonId\n        route {\n          requested\n        }\n        status\n        createdAt\n      }\n    }\n  }\n": types.QuestionHistoryDocument,
    "\n  query DocumentChunks($id: ID!, $strategy: ChunkStrategy!, $limit: Int!, $offset: Int!) {\n    document(id: $id) {\n      id\n      structureCount: chunkCount(strategy: STRUCTURE)\n      fixedCount: chunkCount(strategy: FIXED)\n      chunks(strategy: $strategy, limit: $limit, offset: $offset) {\n        id\n        ordinal\n        text\n        headingPath\n        pageStart\n        pageEnd\n        tokenCount\n        hasEmbedding\n      }\n    }\n  }\n": types.DocumentChunksDocument,
    "\n  mutation CompareQuestion(\n    $documentId: ID!\n    $question: String!\n    $modes: [AnswerMode!]!\n    $strategy: ChunkStrategy!\n  ) {\n    compareQuestion(documentId: $documentId, question: $question, modes: $modes, strategy: $strategy) {\n      id\n      questions {\n        id\n      }\n    }\n  }\n": types.CompareQuestionDocument,
    "\n  query ComparisonDetail($id: ID!) {\n    comparison(id: $id) {\n      id\n      questions {\n        id\n        text\n        mode\n        route {\n          requested\n        }\n      }\n    }\n  }\n": types.ComparisonDetailDocument,
    "\n  query Documents {\n    documents(limit: 20) {\n      id\n      filename\n      status\n      pageCount\n      createdAt\n    }\n  }\n": types.DocumentsDocument,
    "\n  query DocumentOverview($id: ID!) {\n    document(id: $id) {\n      id\n      filename\n      status\n      graphStatus\n      pageCount\n      runs {\n        id\n        status\n        createdAt\n      }\n    }\n  }\n": types.DocumentOverviewDocument,
    "\n  mutation ReprocessDocument($id: ID!) {\n    reprocessDocument(id: $id) {\n      id\n    }\n  }\n": types.ReprocessDocumentDocument,
    "\n  query DocumentGraph($id: ID!) {\n    document(id: $id) {\n      id\n      graphStatus\n      graph {\n        entities {\n          id\n          name\n          type\n          mentions\n          degree\n          communityIds\n        }\n        relations {\n          id\n          sourceId\n          targetId\n          weight\n          description\n        }\n        communities {\n          id\n          level\n          title\n          summary\n          rating\n          size\n          parentId\n          entityIds\n          findings {\n            summary\n            explanation\n          }\n        }\n      }\n    }\n  }\n": types.DocumentGraphDocument,
    "\n  query EntityDetail($id: ID!) {\n    entity(id: $id) {\n      id\n      name\n      type\n      description\n      aliases\n      mentions\n      relations {\n        direction\n        relation {\n          id\n          description\n          weight\n        }\n        other {\n          id\n          name\n          type\n        }\n      }\n      sourceChunks {\n        id\n        pageStart\n        headingPath\n        text\n      }\n    }\n  }\n": types.EntityDetailDocument,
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
export function graphql(source: "\n  fragment QuestionFields on Question {\n    id\n    text\n    strategy\n    mode\n    comparisonId\n    route {\n      requested\n      mode\n      questionType\n      method\n      reason\n      error\n      downgraded\n      signals {\n        entities\n        themeTerms\n        multiHopTerms\n      }\n    }\n    status\n    answer\n    error\n    provider\n    model\n    reranker\n    rerankerError\n    retrievalParams\n    createdAt\n    citations {\n      n\n      chunkId\n    }\n    invalidCitations\n    candidates {\n      chunkId\n      ordinal\n      text\n      headingPath\n      pageStart\n      pageEnd\n      bboxes\n      denseRank\n      denseScore\n      keywordRank\n      keywordScore\n      fusedRank\n      fusedScore\n      rerankRank\n      rerankScore\n      selected\n      vectorRank\n      graphRank\n      passageNumber\n    }\n    timings {\n      step\n      ms\n    }\n    usage {\n      inputTokens\n      outputTokens\n    }\n    answerPath {\n      notes\n      entities {\n        id\n        name\n        type\n        description\n        score\n        seed\n      }\n      relations {\n        id\n        sourceId\n        targetId\n        description\n        weight\n      }\n      communities {\n        id\n        title\n        level\n        summary\n        relevance\n        points\n      }\n    }\n  }\n"): (typeof documents)["\n  fragment QuestionFields on Question {\n    id\n    text\n    strategy\n    mode\n    comparisonId\n    route {\n      requested\n      mode\n      questionType\n      method\n      reason\n      error\n      downgraded\n      signals {\n        entities\n        themeTerms\n        multiHopTerms\n      }\n    }\n    status\n    answer\n    error\n    provider\n    model\n    reranker\n    rerankerError\n    retrievalParams\n    createdAt\n    citations {\n      n\n      chunkId\n    }\n    invalidCitations\n    candidates {\n      chunkId\n      ordinal\n      text\n      headingPath\n      pageStart\n      pageEnd\n      bboxes\n      denseRank\n      denseScore\n      keywordRank\n      keywordScore\n      fusedRank\n      fusedScore\n      rerankRank\n      rerankScore\n      selected\n      vectorRank\n      graphRank\n      passageNumber\n    }\n    timings {\n      step\n      ms\n    }\n    usage {\n      inputTokens\n      outputTokens\n    }\n    answerPath {\n      notes\n      entities {\n        id\n        name\n        type\n        description\n        score\n        seed\n      }\n      relations {\n        id\n        sourceId\n        targetId\n        description\n        weight\n      }\n      communities {\n        id\n        title\n        level\n        summary\n        relevance\n        points\n      }\n    }\n  }\n"];
/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 */
export function graphql(source: "\n  query QuestionDetail($id: ID!) {\n    question(id: $id) {\n      ...QuestionFields\n    }\n  }\n"): (typeof documents)["\n  query QuestionDetail($id: ID!) {\n    question(id: $id) {\n      ...QuestionFields\n    }\n  }\n"];
/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 */
export function graphql(source: "\n  subscription QuestionEvents($questionId: ID!) {\n    questionEvents(questionId: $questionId) {\n      kind\n      message\n      text\n      question {\n        ...QuestionFields\n      }\n    }\n  }\n"): (typeof documents)["\n  subscription QuestionEvents($questionId: ID!) {\n    questionEvents(questionId: $questionId) {\n      kind\n      message\n      text\n      question {\n        ...QuestionFields\n      }\n    }\n  }\n"];
/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 */
export function graphql(source: "\n  mutation AskQuestion(\n    $documentId: ID!\n    $question: String!\n    $strategy: ChunkStrategy!\n    $mode: AnswerMode!\n  ) {\n    askQuestion(documentId: $documentId, question: $question, strategy: $strategy, mode: $mode) {\n      id\n      text\n      status\n      createdAt\n    }\n  }\n"): (typeof documents)["\n  mutation AskQuestion(\n    $documentId: ID!\n    $question: String!\n    $strategy: ChunkStrategy!\n    $mode: AnswerMode!\n  ) {\n    askQuestion(documentId: $documentId, question: $question, strategy: $strategy, mode: $mode) {\n      id\n      text\n      status\n      createdAt\n    }\n  }\n"];
/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 */
export function graphql(source: "\n  query QuestionHistory($documentId: ID!) {\n    document(id: $documentId) {\n      id\n      questions(limit: 20) {\n        id\n        text\n        mode\n        comparisonId\n        route {\n          requested\n        }\n        status\n        createdAt\n      }\n    }\n  }\n"): (typeof documents)["\n  query QuestionHistory($documentId: ID!) {\n    document(id: $documentId) {\n      id\n      questions(limit: 20) {\n        id\n        text\n        mode\n        comparisonId\n        route {\n          requested\n        }\n        status\n        createdAt\n      }\n    }\n  }\n"];
/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 */
export function graphql(source: "\n  query DocumentChunks($id: ID!, $strategy: ChunkStrategy!, $limit: Int!, $offset: Int!) {\n    document(id: $id) {\n      id\n      structureCount: chunkCount(strategy: STRUCTURE)\n      fixedCount: chunkCount(strategy: FIXED)\n      chunks(strategy: $strategy, limit: $limit, offset: $offset) {\n        id\n        ordinal\n        text\n        headingPath\n        pageStart\n        pageEnd\n        tokenCount\n        hasEmbedding\n      }\n    }\n  }\n"): (typeof documents)["\n  query DocumentChunks($id: ID!, $strategy: ChunkStrategy!, $limit: Int!, $offset: Int!) {\n    document(id: $id) {\n      id\n      structureCount: chunkCount(strategy: STRUCTURE)\n      fixedCount: chunkCount(strategy: FIXED)\n      chunks(strategy: $strategy, limit: $limit, offset: $offset) {\n        id\n        ordinal\n        text\n        headingPath\n        pageStart\n        pageEnd\n        tokenCount\n        hasEmbedding\n      }\n    }\n  }\n"];
/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 */
export function graphql(source: "\n  mutation CompareQuestion(\n    $documentId: ID!\n    $question: String!\n    $modes: [AnswerMode!]!\n    $strategy: ChunkStrategy!\n  ) {\n    compareQuestion(documentId: $documentId, question: $question, modes: $modes, strategy: $strategy) {\n      id\n      questions {\n        id\n      }\n    }\n  }\n"): (typeof documents)["\n  mutation CompareQuestion(\n    $documentId: ID!\n    $question: String!\n    $modes: [AnswerMode!]!\n    $strategy: ChunkStrategy!\n  ) {\n    compareQuestion(documentId: $documentId, question: $question, modes: $modes, strategy: $strategy) {\n      id\n      questions {\n        id\n      }\n    }\n  }\n"];
/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 */
export function graphql(source: "\n  query ComparisonDetail($id: ID!) {\n    comparison(id: $id) {\n      id\n      questions {\n        id\n        text\n        mode\n        route {\n          requested\n        }\n      }\n    }\n  }\n"): (typeof documents)["\n  query ComparisonDetail($id: ID!) {\n    comparison(id: $id) {\n      id\n      questions {\n        id\n        text\n        mode\n        route {\n          requested\n        }\n      }\n    }\n  }\n"];
/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 */
export function graphql(source: "\n  query Documents {\n    documents(limit: 20) {\n      id\n      filename\n      status\n      pageCount\n      createdAt\n    }\n  }\n"): (typeof documents)["\n  query Documents {\n    documents(limit: 20) {\n      id\n      filename\n      status\n      pageCount\n      createdAt\n    }\n  }\n"];
/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 */
export function graphql(source: "\n  query DocumentOverview($id: ID!) {\n    document(id: $id) {\n      id\n      filename\n      status\n      graphStatus\n      pageCount\n      runs {\n        id\n        status\n        createdAt\n      }\n    }\n  }\n"): (typeof documents)["\n  query DocumentOverview($id: ID!) {\n    document(id: $id) {\n      id\n      filename\n      status\n      graphStatus\n      pageCount\n      runs {\n        id\n        status\n        createdAt\n      }\n    }\n  }\n"];
/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 */
export function graphql(source: "\n  mutation ReprocessDocument($id: ID!) {\n    reprocessDocument(id: $id) {\n      id\n    }\n  }\n"): (typeof documents)["\n  mutation ReprocessDocument($id: ID!) {\n    reprocessDocument(id: $id) {\n      id\n    }\n  }\n"];
/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 */
export function graphql(source: "\n  query DocumentGraph($id: ID!) {\n    document(id: $id) {\n      id\n      graphStatus\n      graph {\n        entities {\n          id\n          name\n          type\n          mentions\n          degree\n          communityIds\n        }\n        relations {\n          id\n          sourceId\n          targetId\n          weight\n          description\n        }\n        communities {\n          id\n          level\n          title\n          summary\n          rating\n          size\n          parentId\n          entityIds\n          findings {\n            summary\n            explanation\n          }\n        }\n      }\n    }\n  }\n"): (typeof documents)["\n  query DocumentGraph($id: ID!) {\n    document(id: $id) {\n      id\n      graphStatus\n      graph {\n        entities {\n          id\n          name\n          type\n          mentions\n          degree\n          communityIds\n        }\n        relations {\n          id\n          sourceId\n          targetId\n          weight\n          description\n        }\n        communities {\n          id\n          level\n          title\n          summary\n          rating\n          size\n          parentId\n          entityIds\n          findings {\n            summary\n            explanation\n          }\n        }\n      }\n    }\n  }\n"];
/**
 * The graphql function is used to parse GraphQL queries into a document that can be used by GraphQL clients.
 */
export function graphql(source: "\n  query EntityDetail($id: ID!) {\n    entity(id: $id) {\n      id\n      name\n      type\n      description\n      aliases\n      mentions\n      relations {\n        direction\n        relation {\n          id\n          description\n          weight\n        }\n        other {\n          id\n          name\n          type\n        }\n      }\n      sourceChunks {\n        id\n        pageStart\n        headingPath\n        text\n      }\n    }\n  }\n"): (typeof documents)["\n  query EntityDetail($id: ID!) {\n    entity(id: $id) {\n      id\n      name\n      type\n      description\n      aliases\n      mentions\n      relations {\n        direction\n        relation {\n          id\n          description\n          weight\n        }\n        other {\n          id\n          name\n          type\n        }\n      }\n      sourceChunks {\n        id\n        pageStart\n        headingPath\n        text\n      }\n    }\n  }\n"];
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