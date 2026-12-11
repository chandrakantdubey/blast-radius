import type { StylesheetJson } from "cytoscape";

export const COLORS = {
  ink: "#1d2330",
  muted: "#6b7280",
  line: "#b8bfcc",
  service: "#24405f",
  pkg: "#ffffff",
  pkgBorder: "#8a93a3",
  affected: "#c2362b",
  hl: "#d97706",
  severity: {
    CRITICAL: "#8f1d17",
    HIGH: "#c2362b",
    MEDIUM: "#c77d0a",
    LOW: "#4b6b8a",
    UNKNOWN: "#6b7280",
  } as Record<string, string>,
};

export const graphStyle: StylesheetJson = [
  {
    selector: "node",
    style: {
      label: "data(label)",
      "font-family": "Inter, system-ui, sans-serif",
      "font-size": 11,
      color: COLORS.ink,
      "text-valign": "bottom",
      "text-margin-y": 5,
      "text-wrap": "ellipsis",
      "text-max-width": "140px",
      width: 18,
      height: 18,
      "background-color": COLORS.pkg,
      "border-width": 1.5,
      "border-color": COLORS.pkgBorder,
    },
  },
  {
    selector: "node.service",
    style: {
      shape: "round-rectangle",
      width: 34,
      height: 22,
      "background-color": COLORS.service,
      "border-color": COLORS.service,
      "font-weight": 600,
    },
  },
  {
    selector: "node.affected",
    style: { "border-color": COLORS.affected, "border-width": 3.5 },
  },
  {
    selector: "node.advisory",
    style: {
      shape: "diamond",
      width: 26,
      height: 26,
      "background-color": COLORS.severity.UNKNOWN,
      "border-width": 0,
    },
  },
  ...Object.entries(COLORS.severity).map(([sev, color]) => ({
    selector: `node.advisory[severity = "${sev}"]`,
    style: { "background-color": color },
  })),
  {
    selector: "edge",
    style: {
      width: 1.4,
      "line-color": COLORS.line,
      "target-arrow-color": COLORS.line,
      "target-arrow-shape": "triangle",
      "arrow-scale": 0.8,
      "curve-style": "bezier",
    },
  },
  { selector: "edge.direct", style: { width: 2.2, "line-color": "#7d8798", "target-arrow-color": "#7d8798" } },
  { selector: "edge.transitive", style: { "line-style": "dashed", "line-dash-pattern": [5, 3] } },
  {
    selector: "edge.affects",
    style: { "line-color": COLORS.affected, "target-arrow-color": COLORS.affected, "line-style": "dotted" },
  },
  { selector: ".faded", style: { opacity: 0.14 } },
  { selector: "edge.hl", style: { "line-color": COLORS.hl, "target-arrow-color": COLORS.hl, width: 3, "z-index": 10 } },
  { selector: "node.hl", style: { "z-index": 10 } },
  { selector: "node.selected", style: { "overlay-color": COLORS.hl, "overlay-opacity": 0.25, "overlay-padding": 6 } },
];
