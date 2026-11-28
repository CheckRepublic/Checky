// cytoscape-elk ships no types. It is a Cytoscape extension that adds the layout "elk".
declare module "cytoscape-elk" {
  import type cytoscape from "cytoscape";

  const extension: cytoscape.Ext;
  export default extension;
}
