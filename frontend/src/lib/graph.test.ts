import { describe, expect, it } from "vitest";
import type { ExposurePath } from "../api/types";
import { COLLAPSE_THRESHOLD, buildGraph, collapsePaths, pathElementIds, type TaggedPath } from "./graph";

const svc = (name: string) => ({ label: "Service" as const, name, version: null, ecosystem: "npm" });
const pv = (name: string, version: string) => ({ label: "PackageVersion" as const, name, version, ecosystem: "npm" });
const path = (...nodes: ExposurePath["nodes"]): ExposurePath => ({ length: nodes.length - 1, nodes });

describe("buildGraph", () => {
  it("de-duplicates nodes by ecosystem:name@version and edges by endpoints", () => {
    const paths: TaggedPath[] = [
      { service: "web", path: path(svc("web"), pv("a", "1.0.0"), pv("bad", "1.0.0")), advisoryId: "ADV-1", shortest: true },
      { service: "web", path: path(svc("web"), pv("b", "2.0.0"), pv("a", "1.0.0"), pv("bad", "1.0.0")), advisoryId: "ADV-1", shortest: false },
      { service: "api", path: path(svc("api"), pv("bad", "1.0.0")), advisoryId: "ADV-1", shortest: true },
    ];
    const g = buildGraph(paths);
    const ids = g.nodes.map((n) => n.id).sort();
    expect(ids).toEqual(["adv:ADV-1", "pv:npm:a@1.0.0", "pv:npm:b@2.0.0", "pv:npm:bad@1.0.0", "svc:api", "svc:web"]);
    // web->a, a->bad, web->b, b->a, api->bad, adv->bad
    expect(g.edges).toHaveLength(6);
    expect(g.nodes.find((n) => n.id === "pv:npm:bad@1.0.0")?.affected).toBe(true);
    expect(g.nodes.find((n) => n.id === "pv:npm:a@1.0.0")?.affected).toBe(false);
    expect(g.edges.find((e) => e.id === "svc:web->pv:npm:a@1.0.0")?.kind).toBe("direct");
    expect(g.edges.find((e) => e.id === "pv:npm:a@1.0.0->pv:npm:bad@1.0.0")?.kind).toBe("transitive");
    expect(g.edges.find((e) => e.id === "adv:ADV-1->pv:npm:bad@1.0.0")?.kind).toBe("affects");
    expect(g.nodes.every((n) => n.label.length > 0)).toBe(true);
  });

  it("keeps the same version of a package from two services as one node", () => {
    const g = buildGraph([
      { service: "a", path: path(svc("a"), pv("x", "1")), shortest: true },
      { service: "b", path: path(svc("b"), pv("x", "1")), shortest: true },
    ]);
    expect(g.nodes.filter((n) => n.kind === "package")).toHaveLength(1);
  });
});

describe("pathElementIds", () => {
  it("returns the nodes and edges of a path plus the advisory hop", () => {
    const ids = pathElementIds({
      service: "web",
      path: path(svc("web"), pv("a", "1"), pv("bad", "1")),
      advisoryId: "ADV-1",
      shortest: true,
    });
    expect(ids.nodes).toEqual(["svc:web", "pv:npm:a@1", "pv:npm:bad@1", "adv:ADV-1"]);
    expect(ids.edges).toEqual(["svc:web->pv:npm:a@1", "pv:npm:a@1->pv:npm:bad@1", "adv:ADV-1->pv:npm:bad@1"]);
  });

  it("highlights a fix-step path without an advisory node", () => {
    const ids = pathElementIds({ service: "s", path: path(svc("s"), pv("p", "1")), shortest: true, affectedEnd: true });
    expect(ids).toEqual({ nodes: ["svc:s", "pv:npm:p@1"], edges: ["svc:s->pv:npm:p@1"] });
  });
});

/** Builds paths for one service whose graph has exactly `elements` nodes+edges (chain: n nodes, n-1 edges). */
function chainOfSize(elements: number): TaggedPath[] {
  // A path with k package nodes has 1 + k nodes and k edges = 2k + 1 elements.
  const out: TaggedPath[] = [];
  let used = 0;
  let i = 0;
  while (used < elements) {
    const remaining = elements - used;
    const k = Math.max(1, Math.min(10, Math.floor((remaining - 1) / 2)));
    const name = `s${i}`;
    const nodes = [svc(name), ...Array.from({ length: k }, (_, j) => pv(`${name}-p${j}`, "1"))];
    out.push({ service: name, path: path(...nodes), shortest: true });
    used += 2 * k + 1;
    i++;
  }
  return out;
}

describe("collapsePaths", () => {
  it("does not collapse at the threshold", () => {
    const paths = chainOfSize(COLLAPSE_THRESHOLD - 1);
    const g = buildGraph(paths);
    expect(g.nodes.length + g.edges.length).toBeLessThanOrEqual(COLLAPSE_THRESHOLD);
    expect(collapsePaths(paths).collapsed).toBe(false);
  });

  it("above the threshold keeps only the shortest path per service", () => {
    const long = path(svc("web"), ...Array.from({ length: 160 }, (_, j) => pv(`p${j}`, "1")));
    const short = path(svc("web"), pv("direct", "1"));
    const paths: TaggedPath[] = [
      { service: "web", path: long, shortest: false },
      { service: "web", path: short, shortest: true },
    ];
    const g = buildGraph(paths);
    expect(g.nodes.length + g.edges.length).toBeGreaterThan(COLLAPSE_THRESHOLD);
    const r = collapsePaths(paths);
    expect(r.collapsed).toBe(true);
    expect(r.paths).toEqual([paths[1]]);
    expect(collapsePaths(paths, new Set(["web"])).paths).toHaveLength(2);
  });
});
