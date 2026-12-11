import { describe, expect, it } from "vitest";
import fc from "fast-check";
import type { ExposurePath, Scope, Severity } from "../api/types";
import { type Filters, applyFilters, matches } from "./filters";
import { COLLAPSE_THRESHOLD, buildGraph, collapsePaths, type TaggedPath } from "./graph";

const svc = (name: string) => ({ label: "Service" as const, name, version: null, ecosystem: "npm" });
const pv = (name: string) => ({ label: "PackageVersion" as const, name, version: "1", ecosystem: "npm" });

const taggedPath = fc
  .record({
    service: fc.constantFrom("s1", "s2", "s3", "s4"),
    chain: fc.array(fc.integer({ min: 0, max: 400 }), { minLength: 1, maxLength: 40 }),
  })
  .map(({ service, chain }): TaggedPath => {
    const nodes: ExposurePath["nodes"] = [svc(service), ...chain.map((i) => pv(`p${i}`))];
    return { service, path: { length: nodes.length - 1, nodes }, shortest: false };
  });

describe("Property 21: frontend collapse keeps one shortest path per service above 300 elements", () => {
  it("collapses exactly above the threshold", () => {
    fc.assert(
      fc.property(fc.array(taggedPath, { minLength: 1, maxLength: 25 }), (paths) => {
        const g = buildGraph(paths);
        const size = g.nodes.length + g.edges.length;
        const r = collapsePaths(paths);
        if (size <= COLLAPSE_THRESHOLD) {
          expect(r.collapsed).toBe(false);
          expect(r.paths).toBe(paths);
          return;
        }
        expect(r.collapsed).toBe(true);
        const services = new Set(paths.map((p) => p.service));
        expect(new Set(r.paths.map((p) => p.service))).toEqual(services);
        for (const s of services) {
          const kept = r.paths.filter((p) => p.service === s);
          expect(kept).toHaveLength(1);
          const min = Math.min(...paths.filter((p) => p.service === s).map((p) => p.path.length));
          expect(kept[0].path.length).toBe(min);
        }
      }),
      { numRuns: 150 },
    );
  });
});

const SEV: Severity[] = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"];
const ECO = ["npm", "PyPI", "crates.io"];
const SCOPE: Scope[] = ["direct", "transitive"];
const item = fc.record({ severity: fc.constantFrom(...SEV), ecosystem: fc.constantFrom(...ECO), scope: fc.constantFrom(...SCOPE), id: fc.nat() });
const filters = fc.record({
  severity: fc.subarray(SEV).map((a) => new Set(a)),
  ecosystem: fc.subarray(ECO).map((a) => new Set(a)),
  scope: fc.subarray(SCOPE).map((a) => new Set(a)),
}) as fc.Arbitrary<Filters>;

describe("Property 22: filters return a subset that satisfies every active filter", () => {
  it("is an order-preserving subset, and the identity with no filter", () => {
    fc.assert(
      fc.property(fc.array(item, { maxLength: 40 }), filters, (items, f) => {
        const out = applyFilters(items, f, (x) => x);
        let j = 0;
        for (const x of out) {
          while (j < items.length && items[j] !== x) j++;
          expect(j).toBeLessThan(items.length); // found, in order
          j++;
          expect(matches(x, f)).toBe(true);
          if (f.severity.size) expect(f.severity.has(x.severity)).toBe(true);
          if (f.ecosystem.size) expect(f.ecosystem.has(x.ecosystem)).toBe(true);
          if (f.scope.size) expect(f.scope.has(x.scope)).toBe(true);
        }
        expect(out.length).toBe(items.filter((x) => matches(x, f)).length);
        if (!f.severity.size && !f.ecosystem.size && !f.scope.size) expect(out).toBe(items);
      }),
      { numRuns: 300 },
    );
  });
});
