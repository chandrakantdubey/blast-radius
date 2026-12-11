import type { Scope, Severity } from "../api/types";
import { type Filters, NO_FILTERS, isActive, toggle } from "../lib/filters";

const SEVERITIES: Severity[] = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"];
const ECOSYSTEMS = ["npm", "PyPI", "crates.io"];
const SCOPES: Scope[] = ["direct", "transitive"];

interface Props {
  value: Filters;
  onChange: (f: Filters) => void;
  shown: number;
  total: number;
}

function Group<T extends string>({
  label,
  options,
  selected,
  onToggle,
}: {
  label: string;
  options: T[];
  selected: ReadonlySet<T>;
  onToggle: (v: T) => void;
}) {
  return (
    <fieldset className="fgroup">
      <legend>{label}</legend>
      {options.map((o) => (
        <label key={o} className={`chip ${selected.has(o) ? "on" : ""}`}>
          <input type="checkbox" checked={selected.has(o)} onChange={() => onToggle(o)} />
          {o}
        </label>
      ))}
    </fieldset>
  );
}

export function FilterBar({ value, onChange, shown, total }: Props) {
  return (
    <div className="filters" role="group" aria-label="Filters">
      <Group label="Severity" options={SEVERITIES} selected={value.severity} onToggle={(v) => onChange({ ...value, severity: toggle(value.severity, v) })} />
      <Group label="Ecosystem" options={ECOSYSTEMS} selected={value.ecosystem} onToggle={(v) => onChange({ ...value, ecosystem: toggle(value.ecosystem, v) })} />
      <Group label="Scope" options={SCOPES} selected={value.scope} onToggle={(v) => onChange({ ...value, scope: toggle(value.scope, v) })} />
      <span className="muted small" aria-live="polite">
        {isActive(value) ? `${shown} of ${total} shown` : `${total} shown`}
      </span>
      {isActive(value) && (
        <button type="button" className="link small" onClick={() => onChange(NO_FILTERS)}>
          Clear filters
        </button>
      )}
    </div>
  );
}
