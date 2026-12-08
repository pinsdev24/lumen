import { graphql } from "@/graphql/generated";

export const DocumentGraph = graphql(`
  query DocumentGraph($id: ID!) {
    document(id: $id) {
      id
      graphStatus
      graph {
        entities {
          id
          name
          type
          mentions
          degree
          communityIds
        }
        relations {
          id
          sourceId
          targetId
          weight
          description
        }
        communities {
          id
          level
          title
          summary
          rating
          size
          parentId
          entityIds
          findings {
            summary
            explanation
          }
        }
      }
    }
  }
`);

export const EntityDetail = graphql(`
  query EntityDetail($id: ID!) {
    entity(id: $id) {
      id
      name
      type
      description
      aliases
      mentions
      relations {
        direction
        relation {
          id
          description
          weight
        }
        other {
          id
          name
          type
        }
      }
      sourceChunks {
        id
        pageStart
        headingPath
        text
      }
    }
  }
`);
