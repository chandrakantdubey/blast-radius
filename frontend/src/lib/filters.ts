import type { Scope, Severity } from "../api/types";

/** Active filter values; an empty set means "no filter" for that dimension (Requirement 16.6). */
export interface Filters {
  severity: ReadonlySet<Severity>;
  ecosystem: ReadonlySet<string>;
  scope: ReadonlySet<Scope>;
}

export const NO_FILTERS: Filters = { severity: new Set(), ecosystem: new Set(), scope: new Set() };

export interface Filterable {
  severity?: Severity;
  ecosystem: string;
  scope: Scope;
}

export function matches(item: Filterable, f: Filters): boolean {
  return (
    (f.severity.size === 0 || (item.severity !== undefined && f.severity.has(item.severity))) &&
    (f.ecosystem.size === 0 || f.ecosystem.has(item.ecosystem)) &&
    (f.scope.size === 0 || f.scope.has(item.scope))
  );
}

/** Keeps input order; returns the same array when no filter is active. */
export function applyFilters<T>(items: readonly T[], f: Filters, view: (item: T) => Filterable): readonly T[] {
  if (f.severity.size === 0 && f.ecosystem.size === 0 && f.scope.size === 0) return items;
  return items.filter((i) => matches(view(i), f));
}

export function isActive(f: Filters): boolean {
  return f.severity.size + f.ecosystem.size + f.scope.size > 0;
}

export function toggle<T>(set: ReadonlySet<T>, value: T): Set<T> {
  const next = new Set(set);
  if (next.has(value)) next.delete(value);
  else next.add(value);
  return next;
}
