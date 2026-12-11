export type Selection =
  | { kind: "advisory"; id: string }
  | { kind: "service"; name: string }
  | { kind: "package"; ecosystem: string; name: string }
  | { kind: "fixstep"; scope: string | null; rank: number }
  | { kind: "shared" }
  | { kind: "compare" };

export function selectionTitle(s: Selection): string {
  switch (s.kind) {
    case "advisory":
      return s.id;
    case "service":
      return s.name;
    case "package":
      return `${s.ecosystem} · ${s.name}`;
    case "fixstep":
      return `Fix step ${s.rank}`;
    case "shared":
      return "Shared exposure";
    case "compare":
      return "Compare services";
  }
}
