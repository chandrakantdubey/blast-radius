import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "./api/client";
import type { AdvisoryExposureResponse, FixPlanResponse } from "./api/types";
import { GraphView } from "./components/GraphView";
import { Legend } from "./components/Legend";
import { FixPlanPanel, InspectPanel, PathList, ServiceTable } from "./components/Panels";
import { ImportForm } from "./components/ImportForm";
import { CompareView, SharedExposureView } from "./components/Overlap";
import { AdvisoryList, SearchBox, ServiceList } from "./components/Sidebar";
import { SeverityBadge } from "./components/SeverityBadge";
import { Empty, ErrorView, Loading } from "./components/StateViews";
import { FilterBar } from "./components/FilterBar";
import { type Filters, NO_FILTERS, applyFilters } from "./lib/filters";
import { buildGraph, collapsePaths, pathElementIds, type TaggedPath } from "./lib/graph";
import type { Selection } from "./selection";

type Tab = "paths" | "inspect" | "fixplan";

export function pathsFromAdvisory(r: AdvisoryExposureResponse): TaggedPath[] {
  const out: TaggedPath[] = [];
  for (const e of r.exposed_services) {
    const tag = { service: e.service, advisoryId: r.advisory.id, severity: r.advisory.severity };
    out.push({ ...tag, path: e.shortest_path, shortest: true });
    for (const p of e.extra_paths) out.push({ ...tag, path: p, shortest: false });
  }
  return out;
}

export function pathFacets(p: TaggedPath) {
  const last = p.path.nodes[p.path.nodes.length - 1];
  return { severity: p.severity, ecosystem: last?.ecosystem ?? "", scope: p.path.length === 1 ? ("direct" as const) : ("transitive" as const) };
}

export function pathsFromFixStep(plan: FixPlanResponse, rank: number): TaggedPath[] {
  const step = plan.steps.find((s) => s.rank === rank);
  if (!step) return [];
  return step.services.map((s) => ({ service: s.service, path: s.removed_path, shortest: true, affectedEnd: true }));
}

export default function App() {
  const [selection, setSelection] = useState<Selection | null>(null);
  const [tab, setTab] = useState<Tab>("fixplan");
  const [pathIndex, setPathIndex] = useState<number | null>(null);
  const [nodeIdSel, setNodeIdSel] = useState<string | null>(null);
  const [filters, setFiltersRaw] = useState<Filters>(NO_FILTERS);
  const setFilters = (f: Filters) => {
    setFiltersRaw(f);
    setPathIndex(null);
  };

  const select = (s: Selection) => {
    setSelection(s);
    setPathIndex(null);
    setNodeIdSel(null);
    if (s.kind === "advisory" || s.kind === "package") setTab("paths");
  };

  const health = useQuery({ queryKey: ["health"], queryFn: api.health });
  const stats = useQuery({ queryKey: ["stats"], queryFn: api.stats });
  const services = useQuery({ queryKey: ["services"], queryFn: api.services });

  const planScope =
    selection?.kind === "service" ? selection.name : selection?.kind === "fixstep" ? selection.scope : null;
  const plan = useQuery({ queryKey: ["fixplan", planScope], queryFn: () => api.fixPlan(planScope ?? undefined) });

  const advisory = useQuery({
    queryKey: ["advisory", selection?.kind === "advisory" ? selection.id : ""],
    queryFn: () => api.advisoryExposure((selection as { id: string }).id),
    enabled: selection?.kind === "advisory",
  });
  const pkg = useQuery({
    queryKey: ["package", selection?.kind === "package" ? `${selection.ecosystem}:${selection.name}` : ""],
    queryFn: () => {
      const s = selection as { ecosystem: string; name: string };
      return api.packageExposure(s.ecosystem, s.name);
    },
    enabled: selection?.kind === "package",
  });
  const serviceView = useQuery({
    queryKey: ["serviceExposures", selection?.kind === "service" ? selection.name : ""],
    queryFn: () => api.serviceExposures((selection as { name: string }).name),
    enabled: selection?.kind === "service",
  });

  const allPaths: TaggedPath[] = useMemo(() => {
    if (selection?.kind === "advisory" && advisory.data) return pathsFromAdvisory(advisory.data);
    if (selection?.kind === "package" && pkg.data) return pkg.data.advisories.flatMap(pathsFromAdvisory);
    if (selection?.kind === "fixstep" && plan.data) return pathsFromFixStep(plan.data, selection.rank);
    return [];
  }, [selection, advisory.data, pkg.data, plan.data]);

  const visiblePaths = useMemo(() => applyFilters(allPaths, filters, pathFacets) as TaggedPath[], [allPaths, filters]);
  const { paths: drawn, collapsed } = useMemo(() => collapsePaths(visiblePaths), [visiblePaths]);
  const model = useMemo(() => buildGraph(drawn), [drawn]);

  const highlight = useMemo(() => {
    if (pathIndex === null || !visiblePaths[pathIndex]) return null;
    return pathElementIds(visiblePaths[pathIndex]);
  }, [pathIndex, visiblePaths]);

  const selectedNode = model.nodes.find((n) => n.id === nodeIdSel) ?? null;
  const provenance = useMemo((): Record<string, string> | undefined => {
    if (!selectedNode) return undefined;
    if (selectedNode.kind === "service") {
      const s = services.data?.find((x) => x.name === selectedNode.props.name);
      return s ? { source_file: s.source_file, sha256: s.sha256, imported_at: s.imported_at, format: s.format } : undefined;
    }
    if (selectedNode.kind === "advisory" && advisory.data) {
      const a = advisory.data.advisory;
      return { summary: a.summary, source_file: a.source_file, sha256: a.sha256, modified: a.modified };
    }
    return undefined;
  }, [selectedNode, services.data, advisory.data]);

  const centreQuery =
    selection?.kind === "advisory" ? advisory : selection?.kind === "package" ? pkg : selection?.kind === "fixstep" ? plan : null;

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="logo" aria-hidden="true" />
          <div>
            <h1>Blast Radius</h1>
            <p>Which services a vulnerable package reaches, by which path, and what to upgrade first.</p>
          </div>
        </div>
        <div className="storeinfo" aria-label="Store">
          {health.data && (
            <span>
              Relate {health.data.relate_version} · <code>{health.data.store}</code>
              {health.data.read_only ? " · read-only" : ""}
            </span>
          )}
          {stats.data && (
            <span className="muted">
              {stats.data.total_nodes.toLocaleString()} nodes · {stats.data.total_relationships.toLocaleString()} relationships
            </span>
          )}
          {health.isError && <span className="warn">API unreachable</span>}
        </div>
      </header>

      <main className="layout">
        <aside className="left" aria-label="Navigation">
          <SearchBox onSelect={select} />
          <nav className="views" aria-label="Views">
            {(["shared", "compare"] as const).map((k) => (
              <button
                key={k}
                type="button"
                className={`row ${selection?.kind === k ? "active" : ""}`}
                aria-pressed={selection?.kind === k}
                onClick={() => select({ kind: k })}
              >
                <span className="row-main">
                  <span className="row-title">{k === "shared" ? "Shared exposure" : "Compare services"}</span>
                  <span className="row-sub">
                    {k === "shared" ? "Advisories that reach several services" : "Dependency overlap of two services"}
                  </span>
                </span>
              </button>
            ))}
          </nav>
          <section>
            <h2>Services</h2>
            <ServiceList selection={selection} onSelect={select} />
            <details className="import-box">
              <summary>Import a lockfile</summary>
              <ImportForm
                readOnly={health.data?.read_only ?? false}
                onImported={(name) => select({ kind: "service", name })}
              />
            </details>
          </section>
          <section className="grow">
            <h2>Exposed advisories</h2>
            <AdvisoryList selection={selection} onSelect={select} />
          </section>
        </aside>

        <section className="centre" aria-label="Graph">
          {!selection && (
            <Empty>
              <strong>Start with a question.</strong>
              <span>Pick an advisory to see every service it reaches and the dependency path.</span>
              <span>Pick a service to see its exposures, most severe first.</span>
              <span>Pick a fix step on the right to see which paths that upgrade removes.</span>
              <span>Open Shared exposure to see the advisories that reach several services at once.</span>
            </Empty>
          )}

          {selection?.kind === "shared" && (
            <SharedExposureView
              filters={filters}
              onFiltersChange={setFilters}
              onSelectAdvisory={(id) => select({ kind: "advisory", id })}
            />
          )}
          {selection?.kind === "compare" && services.data && (
            <CompareView services={services.data.map((s) => s.name)} />
          )}

          {selection?.kind === "service" && (
            <>
              <div className="centre-head">
                <h2>{selection.name}</h2>
                <span className="muted">Exposures, most severe first. Select an advisory to trace it.</span>
              </div>
              {serviceView.isPending && <Loading label="Loading exposures" />}
              {serviceView.isError && <ErrorView error={serviceView.error} onRetry={() => serviceView.refetch()} />}
              {serviceView.data && (
                <ServiceTable
                  data={serviceView.data}
                  filters={filters}
                  onFiltersChange={setFilters}
                  onSelectAdvisory={(id) => select({ kind: "advisory", id })}
                />
              )}
            </>
          )}

          {centreQuery && (
            <>
              <div className="centre-head">
                {selection?.kind === "advisory" && advisory.data && (
                  <>
                    <h2>
                      {advisory.data.advisory.id} <SeverityBadge severity={advisory.data.advisory.severity} />
                    </h2>
                    <span>{advisory.data.advisory.summary}</span>
                    <span className="muted">
                      Reaches {new Set(advisory.data.exposed_services.map((e) => e.service)).size} service(s)
                      {Object.entries(advisory.data.fixed_versions).map(([k, v]) => ` · ${k} fixed in ${v.join(", ") || "no release"}`)}
                    </span>
                  </>
                )}
                {selection?.kind === "package" && pkg.data && (
                  <>
                    <h2>
                      {selection.name} <span className="tag">{selection.ecosystem}</span>
                    </h2>
                    <span className="muted">{pkg.data.advisories.length} advisories affect versions of this package</span>
                  </>
                )}
                {selection?.kind === "fixstep" && plan.data && (() => {
                  const s = plan.data.steps.find((x) => x.rank === selection.rank);
                  return s ? (
                    <>
                      <h2>
                        Step {s.rank}: {s.package} {s.from_version} → {s.to_version}
                      </h2>
                      <span className="muted">
                        Removes the paths shown and clears {s.advisories_cleared.length} advisories:{" "}
                        {s.advisories_cleared.slice(0, 6).join(", ")}
                        {s.advisories_cleared.length > 6 ? ` and ${s.advisories_cleared.length - 6} more` : ""}
                      </span>
                    </>
                  ) : null;
                })()}
              </div>
              {centreQuery.data && allPaths.length > 0 && (
                <FilterBar value={filters} onChange={setFilters} shown={visiblePaths.length} total={allPaths.length} />
              )}
              {centreQuery.isPending && <Loading label="Tracing paths" />}
              {centreQuery.isError && <ErrorView error={centreQuery.error} onRetry={() => centreQuery.refetch()} />}
              {centreQuery.data && allPaths.length === 0 && <Empty>No service reaches this selection.</Empty>}
              {centreQuery.data && allPaths.length > 0 && visiblePaths.length === 0 && (
                <Empty>No path matches the filters.</Empty>
              )}
              {centreQuery.data && visiblePaths.length > 0 && (
                <>
                  <GraphView
                    model={model}
                    highlight={highlight}
                    selectedNode={nodeIdSel}
                    onSelectNode={(id) => {
                      setNodeIdSel(id);
                      if (id) setTab("inspect");
                    }}
                  />
                  <Legend />
                </>
              )}
            </>
          )}
        </section>

        <aside className="right" aria-label="Details">
          <div className="tabs" role="tablist">
            {(["paths", "inspect", "fixplan"] as Tab[]).map((t) => (
              <button
                key={t}
                type="button"
                role="tab"
                aria-selected={tab === t}
                className={tab === t ? "active" : ""}
                onClick={() => setTab(t)}
              >
                {t === "paths" ? `Paths${visiblePaths.length ? ` (${visiblePaths.length})` : ""}` : t === "inspect" ? "Inspect" : "Fix plan"}
              </button>
            ))}
          </div>
          <div className="tabpanel" role="tabpanel">
            {tab === "paths" && (
              <PathList paths={visiblePaths} selected={pathIndex} onSelect={setPathIndex} collapsed={collapsed} />
            )}
            {tab === "inspect" && (
              <InspectPanel
                node={selectedNode}
                provenance={provenance}
                nodes={model.nodes}
                onSelectNode={(id) => setNodeIdSel(id)}
              />
            )}
            {tab === "fixplan" && (
              <>
                {plan.isPending && <Loading label="Planning upgrades" />}
                {plan.isError && <ErrorView error={plan.error} onRetry={() => plan.refetch()} />}
                {plan.data && (
                  <FixPlanPanel
                    plan={plan.data}
                    selectedRank={selection?.kind === "fixstep" ? selection.rank : null}
                    onSelect={(rank) => {
                      if (rank === null) setSelection(planScope ? { kind: "service", name: planScope } : null);
                      else {
                        setSelection({ kind: "fixstep", scope: planScope, rank });
                        setPathIndex(null);
                        setNodeIdSel(null);
                      }
                    }}
                  />
                )}
              </>
            )}
          </div>
        </aside>
      </main>
    </div>
  );
}
