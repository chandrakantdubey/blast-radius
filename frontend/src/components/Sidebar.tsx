import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Selection } from "../selection";
import { Empty, ErrorView, Loading } from "./StateViews";
import { SeverityBadge } from "./SeverityBadge";
import { EcoBadge } from "./EcoBadge";

interface Props {
  selection: Selection | null;
  onSelect: (s: Selection) => void;
}

export function ServiceList({ selection, onSelect }: Props) {
  const q = useQuery({ queryKey: ["services"], queryFn: api.services });
  if (q.isPending) return <Loading label="Loading services" />;
  if (q.isError) return <ErrorView error={q.error} onRetry={() => q.refetch()} />;
  if (q.data.length === 0) return <Empty>No services imported. Run the reseed command from the README.</Empty>;
  const max = Math.max(1, ...q.data.map((s) => s.exposure_count));
  return (
    <ul className="list" aria-label="Services">
      {q.data.map((s) => {
        const active = selection?.kind === "service" && selection.name === s.name;
        return (
          <li key={s.name}>
            <button
              type="button"
              className={`row ${active ? "active" : ""}`}
              aria-pressed={active}
              onClick={() => onSelect({ kind: "service", name: s.name })}
            >
              <span className="row-main">
                <span className="row-title">{s.name}</span>
                <span className="row-sub">
                  <EcoBadge ecosystem={s.ecosystem} /> {s.package_version_count} versions
                </span>
                <span className="bar" aria-hidden="true">
                  <span style={{ width: `${(100 * s.exposure_count) / max}%` }} />
                </span>
              </span>
              <span className="count" title="Exposures (advisory × affected version)">
                {s.exposure_count}
                <small>exposures</small>
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

export function SearchBox({ onSelect }: Pick<Props, "onSelect">) {
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const q = useQuery({
    queryKey: ["search", query],
    queryFn: () => api.search(query),
    enabled: query.length >= 2,
  });
  return (
    <div className="search">
      <form
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          setQuery(text.trim());
        }}
      >
        <label htmlFor="search-input" className="sr-only">
          Search advisories and packages
        </label>
        <input
          id="search-input"
          type="search"
          placeholder="Search advisories or packages (e.g. lodash, prototype)"
          value={text}
          minLength={2}
          maxLength={200}
          onChange={(e) => setText(e.target.value)}
        />
      </form>
      {query.length >= 2 && (
        <div className="search-results">
          {q.isPending && <Loading label="Searching" />}
          {q.isError && <ErrorView error={q.error} />}
          {q.data && q.data.hits.length === 0 && <Empty>No matches for “{query}”.</Empty>}
          {q.data && q.data.hits.length > 0 && (
            <ul className="list" aria-label="Search results">
              {q.data.hits.map((h) => (
                <li key={`${h.type}:${h.id}`}>
                  <button
                    type="button"
                    className="row"
                    onClick={() =>
                      h.type === "advisory"
                        ? onSelect({ kind: "advisory", id: h.id })
                        : onSelect({ kind: "package", ecosystem: h.ecosystem ?? "", name: h.name ?? "" })
                    }
                  >
                    <span className="row-main">
                      <span className="row-title">{h.type === "advisory" ? h.id : h.name}</span>
                      <span className="row-sub">{h.type === "advisory" ? h.summary : `${h.ecosystem} package`}</span>
                    </span>
                    <span className="tag">{h.type}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

export function AdvisoryList({ selection, onSelect }: Props) {
  const q = useQuery({ queryKey: ["advisories"], queryFn: () => api.advisories(200) });
  if (q.isPending) return <Loading label="Loading advisories" />;
  if (q.isError) return <ErrorView error={q.error} onRetry={() => q.refetch()} />;
  if (q.data.length === 0) return <Empty>No advisory reaches an imported service.</Empty>;
  return (
    <ul className="list" aria-label="Exposed advisories">
      {q.data.map((a) => {
        const active = selection?.kind === "advisory" && selection.id === a.id;
        return (
          <li key={a.id}>
            <button
              type="button"
              className={`row ${active ? "active" : ""}`}
              aria-pressed={active}
              onClick={() => onSelect({ kind: "advisory", id: a.id })}
            >
              <span className="row-main">
                <span className="row-title">{a.id}</span>
                <span className="row-sub">{a.summary}</span>
              </span>
              <SeverityBadge severity={a.severity} />
            </button>
          </li>
        );
      })}
    </ul>
  );
}
