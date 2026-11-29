interface Sized {
  width?: number;
  height?: number;
  measured?: { width?: number; height?: number };
}

/**
 * The canvases build their nodes anew on every hover, selection and event of a round. React Flow
 * takes a node without `measured` for a new one, forgets where its handles are and measures it
 * again, and until then draws none of its edges. When two updates come close together that second
 * measurement can be lost, and every edge stays away. The layout fixes the size of every card, so
 * the size is handed over as measured and React Flow keeps the handles it has.
 */
export function keepMeasured<N extends Sized>(nodes: readonly N[]): N[] {
  return nodes.map((node) => (node.measured || node.width === undefined || node.height === undefined ? node : { ...node, measured: { width: node.width, height: node.height } }));
}
