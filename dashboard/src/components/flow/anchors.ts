/**
 * Where each edge leaves and enters a card, as a vertical offset from the middle of the side.
 * All edges of one side would otherwise meet in a single point and pile up into a thick band;
 * spread along the side in the order of the other end, they fan out without crossing near the card.
 *
 * `boxes` holds the absolute top and the height of every card.
 */
export function spreadAnchors(
  edges: readonly { id: string; source: string; target: string }[],
  boxes: ReadonlyMap<string, { y: number; height: number }>,
): Map<string, { source: number; target: number }> {
  const centre = (id: string) => {
    const box = boxes.get(id);
    return box ? box.y + box.height / 2 : 0;
  };
  const outgoing = new Map<string, typeof edges[number][]>();
  const incoming = new Map<string, typeof edges[number][]>();
  for (const edge of edges) {
    outgoing.set(edge.source, [...(outgoing.get(edge.source) ?? []), edge]);
    incoming.set(edge.target, [...(incoming.get(edge.target) ?? []), edge]);
  }
  const result = new Map<string, { source: number; target: number }>(edges.map((edge) => [edge.id, { source: 0, target: 0 }]));
  const spread = (lists: Map<string, typeof edges[number][]>, side: "source" | "target") => {
    for (const [id, list] of lists) {
      const other = (edge: typeof edges[number]) => centre(side === "source" ? edge.target : edge.source);
      list.sort((a, b) => other(a) - other(b) || a.id.localeCompare(b.id));
      const height = boxes.get(id)?.height ?? 40;
      // At most 7px apart, and never closer than 9px to the rounded corners of the card.
      const step = list.length > 1 ? Math.min(7, (height - 18) / (list.length - 1)) : 0;
      list.forEach((edge, position) => {
        const entry = result.get(edge.id);
        if (entry) entry[side] = (position - (list.length - 1) / 2) * step;
      });
    }
  };
  spread(outgoing, "source");
  spread(incoming, "target");
  return result;
}
