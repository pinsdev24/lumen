import { graphql } from "@/graphql/generated";

export const QuestionFields = graphql(`
  fragment QuestionFields on Question {
    id
    text
    strategy
    mode
    reasoning
    comparisonId
    route {
      requested
      mode
      questionType
      method
      reason
      error
      downgraded
      signals {
        entities
        themeTerms
        multiHopTerms
      }
    }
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
      vectorRank
      graphRank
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
    answerPath {
      notes
      entities {
        id
        name
        type
        description
        score
        seed
      }
      relations {
        id
        sourceId
        targetId
        description
        weight
      }
      communities {
        id
        title
        level
        summary
        relevance
        points
      }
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
  mutation AskQuestion(
    $documentId: ID!
    $question: String!
    $strategy: ChunkStrategy!
    $mode: AnswerMode!
    $reasoning: Boolean!
  ) {
    askQuestion(
      documentId: $documentId
      question: $question
      strategy: $strategy
      mode: $mode
      reasoning: $reasoning
    ) {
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
        mode
        comparisonId
        route {
          requested
        }
        status
        createdAt
      }
    }
  }
`);

export const ChatModelQuery = graphql(`
  query ChatModel {
    chatModel {
      provider
      model
      reasoning
    }
  }
`);
