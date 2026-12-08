import { graphql } from "@/graphql/generated";

export const QuestionFields = graphql(`
  fragment QuestionFields on Question {
    id
    text
    strategy
    status
    answer
    error
    provider
    model
    reranker
    rerankerError
    retrievalParams
    createdAt
    citations {
      n
      chunkId
    }
    invalidCitations
    candidates {
      chunkId
      ordinal
      text
      headingPath
      pageStart
      pageEnd
      bboxes
      denseRank
      denseScore
      keywordRank
      keywordScore
      fusedRank
      fusedScore
      rerankRank
      rerankScore
      selected
      passageNumber
    }
    timings {
      step
      ms
    }
    usage {
      inputTokens
      outputTokens
    }
  }
`);

export const QuestionQuery = graphql(`
  query QuestionDetail($id: ID!) {
    question(id: $id) {
      ...QuestionFields
    }
  }
`);

export const QuestionEvents = graphql(`
  subscription QuestionEvents($questionId: ID!) {
    questionEvents(questionId: $questionId) {
      kind
      message
      text
      question {
        ...QuestionFields
      }
    }
  }
`);

export const AskQuestion = graphql(`
  mutation AskQuestion($documentId: ID!, $question: String!, $strategy: ChunkStrategy!) {
    askQuestion(documentId: $documentId, question: $question, strategy: $strategy) {
      id
      text
      status
      createdAt
    }
  }
`);

export const QuestionHistory = graphql(`
  query QuestionHistory($documentId: ID!) {
    document(id: $documentId) {
      id
      questions(limit: 20) {
        id
        text
        status
        createdAt
      }
    }
  }
`);
