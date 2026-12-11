import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

// Requirement 16.4: text/background pairs used in styles.css meet 4.5:1.
const css = readFileSync(resolve(__dirname, "../styles.css"), "utf8");
const hex = (selector: string, prop: string): string => {
  const block = css.split(selector)[1]?.split("}")[0] ?? "";
  const m = block.match(new RegExp(`${prop}:\\s*(#[0-9a-fA-F]{6})`));
  if (!m) throw new Error(`${selector} ${prop} not found`);
  return m[1];
};
const lum = (h: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (a: string, b: string) => {
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
};

describe("colour contrast", () => {
  it("severity badges (white text) meet 4.5:1", () => {
    for (const s of ["critical", "high", "medium", "low", "unknown"]) {
      expect(ratio("#ffffff", hex(`.sev-${s} {`, "background"))).toBeGreaterThanOrEqual(4.5);
    }
  });
  it("body, muted and accent text meet 4.5:1 on white and on the page background", () => {
    const vars = Object.fromEntries([...css.matchAll(/--([a-z]+):\s*(#[0-9a-f]{6})/g)].map((m) => [m[1], m[2]]));
    for (const fg of [vars.ink, vars.muted, vars.accent, vars.danger]) {
      expect(ratio(fg, "#ffffff")).toBeGreaterThanOrEqual(4.5);
      expect(ratio(fg, vars.bg)).toBeGreaterThanOrEqual(4.5);
    }
  });
});
