import { graphql } from "@/graphql/generated";

export const CompareQuestion = graphql(`
  mutation CompareQuestion(
    $documentId: ID!
    $question: String!
    $modes: [AnswerMode!]!
    $strategy: ChunkStrategy!
  ) {
    compareQuestion(documentId: $documentId, question: $question, modes: $modes, strategy: $strategy) {
      id
      questions {
        id
      }
    }
  }
`);

export const ComparisonQuery = graphql(`
  query ComparisonDetail($id: ID!) {
    comparison(id: $id) {
      id
      questions {
        id
        text
        mode
        route {
          requested
        }
      }
    }
  }
`);
