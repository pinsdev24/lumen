import type { GraphLink, GraphNode } from "./GraphCanvas";

export const MAX_SLOTS = 8;

type Entity = { id: string; name: string; mentions: number; communityIds: string[] };
type Community = { id: string; level: number; size: number };
type Relation = { sourceId: string; targetId: string; weight: number };

/** The colour slot of each fine (level 0) community: the eight largest get the eight
 * categorical slots in order, the rest share "other" (-1). Slots follow the community,
 * so filtering never repaints the survivors. */
export function communitySlots(communities: Community[]): Map<string, number> {
  const fine = communities.filter((c) => c.level === 0 && c.size > 1).sort((a, b) => b.size - a.size);
  return new Map(fine.map((c, i) => [c.id, i < MAX_SLOTS ? i : -1]));
}

/** Entities and relations as canvas nodes and links, each node coloured by its community. */
export function toGraph(
  entities: Entity[],
  relations: Relation[],
  slots: Map<string, number>,
): { nodes: GraphNode[]; links: GraphLink[] } {
  const nodes = entities.map((e) => {
    const slot = e.communityIds.map((c) => slots.get(c)).find((s) => s !== undefined);
    return { id: e.id, label: e.name, size: e.mentions, group: slot ?? -1 };
  });
  const links = relations.map((r) => ({ source: r.sourceId, target: r.targetId, weight: r.weight }));
  return { nodes, links };
}
