import type { FixPlanResponse, ServiceExposureResponse } from "../api/types";
import { type Filters, applyFilters } from "../lib/filters";
import { FilterBar } from "./FilterBar";
import type { GraphNode, TaggedPath } from "../lib/graph";
import { pathText } from "../lib/graph";
import { Empty } from "./StateViews";
import { SeverityBadge } from "./SeverityBadge";

interface PathListProps {
  paths: TaggedPath[];
  selected: number | null;
  onSelect: (index: number | null) => void;
  collapsed: boolean;
}

export function PathList({ paths, selected, onSelect, collapsed }: PathListProps) {
  if (paths.length === 0) return <Empty>No exposure paths for this selection.</Empty>;
  return (
    <div>
      {collapsed && (
        <p className="note">The graph is large, so only the shortest path per service is drawn. All paths are listed here.</p>
      )}
      <ol className="paths" aria-label="Exposure paths">
        {paths.map((p, i) => (
          <li key={i}>
            <button
              type="button"
              className={`path ${selected === i ? "active" : ""}`}
              aria-pressed={selected === i}
              onClick={() => onSelect(selected === i ? null : i)}
            >
              <span className="path-head">
                <strong>{p.service}</strong>
                <span className="muted">
                  {p.path.length} hop{p.path.length === 1 ? "" : "s"} · {p.path.length === 1 ? "direct" : "transitive"}
                  {p.shortest ? " · shortest" : ""}
                </span>
                {p.severity && <SeverityBadge severity={p.severity} />}
              </span>
              <span className="path-text">{pathText(p.path)}</span>
              {p.advisoryId && <span className="muted small">{p.advisoryId}</span>}
            </button>
          </li>
        ))}
      </ol>
    </div>
  );
}

interface InspectProps {
  node: GraphNode | null;
  provenance?: Record<string, string>;
  /** Nodes in the graph, offered as a keyboard-accessible list when nothing is selected (Req 16.2). */
  nodes?: GraphNode[];
  onSelectNode?: (id: string) => void;
}

const KIND_LABEL = { service: "Service", package: "PackageVersion", advisory: "Advisory" } as const;

export function InspectPanel({ node, provenance, nodes = [], onSelectNode }: InspectProps) {
  if (!node) {
    if (nodes.length === 0 || !onSelectNode) return <Empty>Select a node in the graph to see its properties.</Empty>;
    return (
      <div>
        <p className="muted small">Select a node in the graph, or pick one from this list.</p>
        <ul className="list" aria-label="Nodes in the graph">
          {nodes.map((n) => (
            <li key={n.id}>
              <button type="button" className="row" onClick={() => onSelectNode(n.id)}>
                <span className="row-main">
                  <span className="row-title">{n.label}</span>
                  <span className="row-sub">{KIND_LABEL[n.kind]}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    );
  }
  const rows = { ...node.props, ...(provenance ?? {}) };
  return (
    <div className="inspect">
      <h3>
        <span className="tag">{node.kind === "package" ? "PackageVersion" : node.kind === "service" ? "Service" : "Advisory"}</span>{" "}
        {node.label}
      </h3>
      {node.affected && <p className="warn">This version is affected by the selected advisory.</p>}
      <dl>
        {Object.entries(rows).map(([k, v]) => (
          <div key={k} className="kv">
            <dt>{k}</dt>
            <dd>{v || "—"}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

interface FixPlanProps {
  plan: FixPlanResponse;
  selectedRank: number | null;
  onSelect: (rank: number | null) => void;
}

export function FixPlanPanel({ plan, selectedRank, onSelect }: FixPlanProps) {
  const cleared = plan.total_pairs - plan.remaining_pairs;
  return (
    <div className="fixplan">
      <p className="summary">
        {plan.steps.length} upgrades clear {cleared} of {plan.total_pairs} service–advisory exposures
        {plan.scope === "all" ? " across all services" : ` in ${plan.scope}`}.{" "}
        {plan.unfixable.length > 0 && `${plan.unfixable.length} have no fixed version in the snapshot.`}
      </p>
      <p className="note">{plan.disclaimer}</p>
      {plan.steps.length === 0 && <Empty>Nothing to fix.</Empty>}
      <ol className="steps" aria-label="Fix plan steps">
        {plan.steps.map((s) => {
          const active = selectedRank === s.rank;
          return (
            <li key={s.rank}>
              <button
                type="button"
                className={`step ${active ? "active" : ""}`}
                aria-pressed={active}
                onClick={() => onSelect(active ? null : s.rank)}
              >
                <span className="step-head">
                  <span className="rank">{s.rank}</span>
                  <strong>{s.package}</strong>
                  <span className="ver">
                    {s.from_version} → {s.to_version}
                  </span>
                </span>
                <span className="muted small">
                  clears {s.cleared_pairs} exposure{s.cleared_pairs === 1 ? "" : "s"} · {s.advisories_cleared.length} advisor
                  {s.advisories_cleared.length === 1 ? "y" : "ies"} ·{" "}
                  {s.services.map((x) => `${x.service} (${x.scope === "direct" ? "upgrade" : "pin/override"})`).join(", ")}
                </span>
              </button>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

interface ServiceTableProps {
  data: ServiceExposureResponse;
  filters: Filters;
  onFiltersChange: (f: Filters) => void;
  onSelectAdvisory: (id: string) => void;
}

export function ServiceTable({ data, filters, onFiltersChange, onSelectAdvisory }: ServiceTableProps) {
  if (data.entries.length === 0) return <Empty>{data.service} has no known exposure in the loaded advisories.</Empty>;
  const entries = applyFilters(data.entries, filters, (e) => ({ severity: e.severity, ecosystem: e.affected.ecosystem, scope: e.scope }));
  return (
    <>
    <FilterBar value={filters} onChange={onFiltersChange} shown={entries.length} total={data.entries.length} />
    <div className="table-wrap">
      <table className="table">
        <caption className="sr-only">Exposures of {data.service}, most severe first</caption>
        <thead>
          <tr>
            <th scope="col">Severity</th>
            <th scope="col">Advisory</th>
            <th scope="col">Affected version</th>
            <th scope="col">Path</th>
            <th scope="col">Fixed in</th>
          </tr>
        </thead>
        <tbody>
          {entries.map((e) => (
            <tr key={`${e.advisory_id}:${e.affected.name}@${e.affected.version}`}>
              <td>
                <SeverityBadge severity={e.severity} />
              </td>
              <td>
                <button type="button" className="link" onClick={() => onSelectAdvisory(e.advisory_id)}>
                  {e.advisory_id}
                </button>
                <div className="muted small">{e.summary}</div>
              </td>
              <td className="mono">
                {e.affected.name}@{e.affected.version}
              </td>
              <td className="small">
                {e.scope === "direct" ? "direct" : `${e.shortest_path.length} hops`}
                <div className="muted">{pathText(e.shortest_path)}</div>
              </td>
              <td className="mono small">{e.fixed_versions.join(", ") || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    </>
  );
}
