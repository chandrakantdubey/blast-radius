import type { ExposurePath, PathNode, Severity } from "../api/types";

/** One path to draw, tagged with the advisory it leads to (if any). */
export interface TaggedPath {
  service: string;
  path: ExposurePath;
  advisoryId?: string;
  severity?: Severity;
  /** true for the shortest path of its (service, affected version) pair */
  shortest: boolean;
  /** mark the last node as affected even without an advisory node (fix-plan view) */
  affectedEnd?: boolean;
}

export type NodeKind = "service" | "package" | "advisory";

export interface GraphNode {
  id: string;
  kind: NodeKind;
  label: string;
  affected: boolean;
  severity?: Severity;
  props: Record<string, string>;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  /** direct = Service USES_VERSION, transitive = DEPENDS_ON, affects = Advisory AFFECTS */
  kind: "direct" | "transitive" | "affects";
}

export interface GraphModel {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export const COLLAPSE_THRESHOLD = 300;

export function nodeId(n: PathNode): string {
  return n.label === "Service" ? `svc:${n.name}` : `pv:${n.ecosystem ?? ""}:${n.name}@${n.version ?? ""}`;
}

export function advisoryNodeId(id: string): string {
  return `adv:${id}`;
}

export function edgeId(source: string, target: string): string {
  return `${source}->${target}`;
}

/** Node and edge ids a path touches, including the advisory hop when tagged. */
export function pathElementIds(p: TaggedPath): { nodes: string[]; edges: string[] } {
  const nodes = p.path.nodes.map(nodeId);
  const edges: string[] = [];
  for (let i = 1; i < nodes.length; i++) edges.push(edgeId(nodes[i - 1], nodes[i]));
  if (p.advisoryId) {
    const adv = advisoryNodeId(p.advisoryId);
    edges.push(edgeId(adv, nodes[nodes.length - 1]));
    nodes.push(adv);
  }
  return { nodes, edges };
}

/** De-duplicated graph from a set of paths. Nodes keyed by ecosystem:name@version. */
export function buildGraph(paths: TaggedPath[]): GraphModel {
  const nodes = new Map<string, GraphNode>();
  const edges = new Map<string, GraphEdge>();
  for (const tp of paths) {
    const ns = tp.path.nodes;
    ns.forEach((n, i) => {
      const id = nodeId(n);
      const isLast = i === ns.length - 1;
      const existing = nodes.get(id);
      if (existing) {
        if (isLast && (tp.advisoryId || tp.affectedEnd) && !existing.affected) {
          existing.affected = true;
          existing.label = `${existing.label} (affected)`;
        }
        return;
      }
      nodes.set(id, {
        id,
        kind: n.label === "Service" ? "service" : "package",
        label: n.label === "Service" ? n.name : `${n.name}@${n.version ?? "?"}${isLast && (tp.advisoryId || tp.affectedEnd) ? " (affected)" : ""}`,
        affected: isLast && Boolean(tp.advisoryId || tp.affectedEnd),
        props:
          n.label === "Service"
            ? { name: n.name, ecosystem: n.ecosystem ?? "" }
            : { name: n.name, version: n.version ?? "", ecosystem: n.ecosystem ?? "" },
      });
    });
    for (let i = 1; i < ns.length; i++) {
      const s = nodeId(ns[i - 1]);
      const t = nodeId(ns[i]);
      const id = edgeId(s, t);
      if (!edges.has(id)) edges.set(id, { id, source: s, target: t, kind: i === 1 ? "direct" : "transitive" });
    }
    if (tp.advisoryId) {
      const adv = advisoryNodeId(tp.advisoryId);
      if (!nodes.has(adv)) {
        nodes.set(adv, {
          id: adv,
          kind: "advisory",
          label: `${tp.advisoryId} · ${tp.severity ?? "UNKNOWN"}`,
          affected: false,
          severity: tp.severity,
          props: { id: tp.advisoryId, severity: tp.severity ?? "UNKNOWN" },
        });
      }
      const last = nodeId(ns[ns.length - 1]);
      const id = edgeId(adv, last);
      if (!edges.has(id)) edges.set(id, { id, source: adv, target: last, kind: "affects" });
    }
  }
  return { nodes: [...nodes.values()], edges: [...edges.values()] };
}

/**
 * Above COLLAPSE_THRESHOLD elements, keep only the shortest path of each service
 * (Requirement 15.7). `expanded` services keep all their paths.
 */
export function collapsePaths(
  paths: TaggedPath[],
  expanded: ReadonlySet<string> = new Set(),
): { paths: TaggedPath[]; collapsed: boolean } {
  const full = buildGraph(paths);
  if (full.nodes.length + full.edges.length <= COLLAPSE_THRESHOLD) return { paths, collapsed: false };
  const best = new Map<string, TaggedPath>();
  for (const p of paths) {
    if (expanded.has(p.service)) continue;
    const cur = best.get(p.service);
    if (!cur || p.path.length < cur.path.length) best.set(p.service, p);
  }
  const kept = paths.filter((p) => expanded.has(p.service) || best.get(p.service) === p);
  return { paths: kept, collapsed: true };
}

export const SEVERITY_ORDER: Severity[] = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"];

export function pathText(p: ExposurePath): string {
  return p.nodes.map((n) => (n.label === "Service" ? n.name : `${n.name}@${n.version}`)).join(" → ");
}
