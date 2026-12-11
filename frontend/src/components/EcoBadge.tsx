export function EcoBadge({ ecosystem }: { ecosystem: string }) {
  const cls = ecosystem === "npm" ? "eco-npm" : ecosystem === "PyPI" ? "eco-pypi" : ecosystem === "crates.io" ? "eco-crates" : "";
  return <span className={`eco ${cls}`}>{ecosystem}</span>;
}
