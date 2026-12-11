import type { Severity } from "../api/types";

export function SeverityBadge({ severity }: { severity: Severity }) {
  return <span className={`sev sev-${severity.toLowerCase()}`}>{severity}</span>;
}
