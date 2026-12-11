import { useEffect, useRef } from "react";
import cytoscape, { type Core, type ElementDefinition } from "cytoscape";
import dagre from "cytoscape-dagre";
import type { GraphModel } from "../lib/graph";
import { graphStyle } from "../graph/style";

cytoscape.use(dagre);

interface Props {
  model: GraphModel;
  highlight: { nodes: string[]; edges: string[] } | null;
  selectedNode: string | null;
  onSelectNode: (id: string | null) => void;
}

export function toElements(model: GraphModel): ElementDefinition[] {
  return [
    ...model.nodes.map((n) => ({
      group: "nodes" as const,
      data: { id: n.id, label: n.label, kind: n.kind, severity: n.severity ?? "" },
      classes: [n.kind, n.affected ? "affected" : ""].filter(Boolean).join(" "),
    })),
    ...model.edges.map((e) => ({
      group: "edges" as const,
      data: { id: e.id, source: e.source, target: e.target },
      classes: e.kind,
    })),
  ];
}

export function GraphView({ model, highlight, selectedNode, onSelectNode }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const cy = useRef<Core | null>(null);
  const onSelect = useRef(onSelectNode);
  onSelect.current = onSelectNode;

  useEffect(() => {
    if (!host.current) return;
    const instance = cytoscape({
      container: host.current,
      elements: toElements(model),
      style: graphStyle,
      layout: { name: "dagre", rankDir: "LR", nodeSep: 18, rankSep: 70, edgeSep: 8 } as cytoscape.LayoutOptions,
      minZoom: 0.15,
      maxZoom: 2.5,
      wheelSensitivity: 0.25,
      boxSelectionEnabled: false,
    });
    if (instance.zoom() > 1.2) {
      instance.zoom(1.2);
      instance.center();
    }
    instance.on("tap", "node", (evt) => onSelect.current(evt.target.id()));
    instance.on("tap", (evt) => {
      if (evt.target === instance) onSelect.current(null);
    });
    cy.current = instance;
    return () => {
      instance.destroy();
      cy.current = null;
    };
  }, [model]);

  useEffect(() => {
    const c = cy.current;
    if (!c) return;
    c.batch(() => {
      c.elements().removeClass("faded hl");
      if (highlight) {
        const keep = new Set([...highlight.nodes, ...highlight.edges]);
        c.elements().forEach((el) => {
          el.addClass(keep.has(el.id()) ? "hl" : "faded");
        });
      }
      c.nodes().removeClass("selected");
      if (selectedNode) c.getElementById(selectedNode).addClass("selected");
    });
  }, [highlight, selectedNode, model]);

  const zoom = (f: number) => {
    const c = cy.current;
    if (c) c.zoom({ level: c.zoom() * f, renderedPosition: { x: c.width() / 2, y: c.height() / 2 } });
  };

  return (
    <div className="graph-wrap">
      <div
        ref={host}
        className="graph-canvas"
        role="img"
        aria-label={`Dependency graph with ${model.nodes.length} nodes and ${model.edges.length} relationships. Use the Paths list to navigate it with the keyboard.`}
        data-testid="graph"
        data-nodes={model.nodes.length}
      />
      <div className="graph-tools">
        <button type="button" onClick={() => zoom(1.25)} aria-label="Zoom in">+</button>
        <button type="button" onClick={() => zoom(0.8)} aria-label="Zoom out">−</button>
        <button type="button" onClick={() => cy.current?.fit(undefined, 30)} aria-label="Fit graph">Fit</button>
      </div>
    </div>
  );
}
