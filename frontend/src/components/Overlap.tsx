import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { AffectedVersion, SharedExposureEntry } from "../api/types";
import { type Filters, isActive, matches } from "../lib/filters";
import { FilterBar } from "./FilterBar";
import { Empty, ErrorView, Loading } from "./StateViews";
import { SeverityBadge } from "./SeverityBadge";

const pv = (p: AffectedVersion) => `${p.name}@${p.version}`;

/** Keeps the services of an entry that match ecosystem/scope; drops entries left empty or of another severity. */
export function filterShared(entries: SharedExposureEntry[], f: Filters): SharedExposureEntry[] {
  if (!isActive(f)) return entries;
  return entries.flatMap((e) => {
    const services = e.services.filter((s) =>
      matches({ severity: e.severity, ecosystem: s.package.ecosystem, scope: s.path_length === 1 ? "direct" : "transitive" }, f),
    );
    return services.length ? [{ ...e, services, service_count: services.length }] : [];
  });
}

interface SharedProps {
  filters: Filters;
  onFiltersChange: (f: Filters) => void;
  onSelectAdvisory: (id: string) => void;
}

export function SharedExposureView({ filters, onFiltersChange, onSelectAdvisory }: SharedProps) {
  const [minServices, setMinServices] = useState(2);
  const q = useQuery({ queryKey: ["shared", minServices], queryFn: () => api.sharedExposure(minServices) });
  return (
    <>
      <div className="centre-head">
        <h2>Shared exposure</h2>
        <span className="muted">
          Advisories that reach several services at once: systemic exposure, ordered by how many services each reaches.
        </span>
        <label className="inline">
          At least{" "}
          <select value={minServices} onChange={(e) => setMinServices(Number(e.target.value))} aria-label="Minimum services">
            {[1, 2, 3, 4, 5].map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>{" "}
          service(s)
        </label>
      </div>
      {q.isPending && <Loading label="Grouping exposures" />}
      {q.isError && <ErrorView error={q.error} onRetry={() => q.refetch()} />}
      {q.data && q.data.entries.length === 0 && <Empty>No advisory reaches {minServices} or more services.</Empty>}
      {q.data && q.data.entries.length > 0 && (
        <FilterBar value={filters} onChange={onFiltersChange} shown={filterShared(q.data.entries, filters).length} total={q.data.entries.length} />
      )}
      {q.data && q.data.entries.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <caption className="sr-only">Advisories by number of exposed services</caption>
            <thead>
              <tr>
                <th scope="col">Services</th>
                <th scope="col">Severity</th>
                <th scope="col">Advisory</th>
                <th scope="col">Exposed through</th>
              </tr>
            </thead>
            <tbody>
              {filterShared(q.data.entries, filters).map((e) => (
                <tr key={e.advisory_id}>
                  <td className="num">{e.service_count}</td>
                  <td>
                    <SeverityBadge severity={e.severity} />
                  </td>
                  <td>
                    <button type="button" className="link" onClick={() => onSelectAdvisory(e.advisory_id)}>
                      {e.advisory_id}
                    </button>
                    <div className="muted small">{e.summary}</div>
                  </td>
                  <td className="small">
                    {e.services.map((s) => (
                      <div key={s.service}>
                        <strong>{s.service}</strong> <span className="mono">{pv(s.package)}</span>{" "}
                        <span className="muted">
                          ({s.path_length === 1 ? "direct" : `${s.path_length} hops`})
                        </span>
                      </div>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function VersionList({ title, items }: { title: string; items: AffectedVersion[] }) {
  return (
    <section className="cmp-col">
      <h3>
        {title} <span className="count">{items.length}</span>
      </h3>
      {items.length === 0 ? (
        <p className="muted small">None.</p>
      ) : (
        <ul className="mono small cmp-list">
          {items.map((p) => (
            <li key={`${p.ecosystem}:${pv(p)}`}>{pv(p)}</li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function CompareView({ services }: { services: string[] }) {
  const [a, setA] = useState(services[0] ?? "");
  const [b, setB] = useState(services[1] ?? "");
  const ready = a !== "" && b !== "" && a !== b;
  const q = useQuery({ queryKey: ["compare", a, b], queryFn: () => api.compare(a, b), enabled: ready });
  const pick = (value: string, set: (v: string) => void, label: string) => (
    <select value={value} onChange={(e) => set(e.target.value)} aria-label={label}>
      {services.map((s) => (
        <option key={s} value={s}>
          {s}
        </option>
      ))}
    </select>
  );
  return (
    <>
      <div className="centre-head">
        <h2>Compare services</h2>
        <span className="muted">
          Package versions reachable from each service along its own lockfile edges, and what they share.
        </span>
        <div className="inline">
          {pick(a, setA, "First service")} <span className="muted">vs</span> {pick(b, setB, "Second service")}
        </div>
      </div>
      {!ready && <Empty>Pick two different services.</Empty>}
      {ready && q.isPending && <Loading label="Comparing" />}
      {ready && q.isError && <ErrorView error={q.error} onRetry={() => q.refetch()} />}
      {ready && q.data && (
        <>
          <p className="summary">
            Jaccard similarity <strong>{q.data.jaccard.toFixed(3)}</strong>: {q.data.shared.length} shared,{" "}
            {q.data.only_a.length} only in {q.data.a}, {q.data.only_b.length} only in {q.data.b}.
          </p>
          <div className="cmp">
            <VersionList title="Shared" items={q.data.shared} />
            <VersionList title={`Only ${q.data.a}`} items={q.data.only_a} />
            <VersionList title={`Only ${q.data.b}`} items={q.data.only_b} />
          </div>
        </>
      )}
    </>
  );
}
