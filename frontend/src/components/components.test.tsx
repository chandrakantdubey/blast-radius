import { describe, expect, it, vi, afterEach } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { ApiError } from "../api/client";
import type { FixPlanResponse, ServiceInfo } from "../api/types";
import { pathsFromAdvisory, pathsFromFixStep } from "../App";
import { NO_FILTERS } from "../lib/filters";
import { FixPlanPanel, InspectPanel, PathList } from "./Panels";
import { ServiceList } from "./Sidebar";
import { Empty, ErrorView, Loading } from "./StateViews";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function withQuery(ui: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>{ui}</QueryClientProvider>;
}

const SERVICE: ServiceInfo = {
  name: "web",
  format: "npm-lock",
  ecosystem: "npm",
  source_file: "package-lock.json",
  sha256: "abc",
  imported_at: "2026-12-11T00:00:00Z",
  package_version_count: 12,
  direct_count: 3,
  exposure_count: 4,
};

const PLAN: FixPlanResponse = {
  scope: "all",
  total_pairs: 3,
  remaining_pairs: 0,
  disclaimer: "This plan is greedy.",
  unfixable: [],
  steps: [
    {
      rank: 1,
      ecosystem: "npm",
      package: "lodash",
      from_version: "4.17.15",
      to_version: "4.17.21",
      cleared_pairs: 2,
      remaining_pairs: 1,
      advisories_cleared: ["ADV-1"],
      services: [
        {
          service: "web",
          scope: "transitive",
          removed_path: {
            length: 2,
            nodes: [
              { label: "Service", name: "web", version: null, ecosystem: "npm" },
              { label: "PackageVersion", name: "a", version: "1", ecosystem: "npm" },
              { label: "PackageVersion", name: "lodash", version: "4.17.15", ecosystem: "npm" },
            ],
          },
        },
      ],
    },
    {
      rank: 2,
      ecosystem: "npm",
      package: "minimist",
      from_version: "0.0.8",
      to_version: "1.2.6",
      cleared_pairs: 1,
      remaining_pairs: 0,
      advisories_cleared: ["ADV-2"],
      services: [],
    },
  ],
};

describe("state views", () => {
  it("render loading, empty and error with the error code", () => {
    render(
      <>
        <Loading label="Loading services" />
        <Empty>Nothing here</Empty>
        <ErrorView error={new ApiError(404, { code: "service_not_found", message: "No such service", details: [] })} />
      </>,
    );
    expect(screen.getByRole("status")).toHaveTextContent("Loading services");
    expect(screen.getByText("Nothing here")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("service_not_found");
  });
});

describe("ServiceList", () => {
  it("renders services from the API with counts from the response", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify([SERVICE]), { status: 200 }));
    const onSelect = vi.fn();
    render(withQuery(<ServiceList selection={null} onSelect={onSelect} />));
    const button = await screen.findByRole("button", { name: /web/ });
    expect(button).toHaveTextContent("12 versions");
    expect(button).toHaveTextContent("4");
    fireEvent.click(button);
    expect(onSelect).toHaveBeenCalledWith({ kind: "service", name: "web" });
  });

  it("shows the API error code", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ error: { code: "store_unavailable", message: "down", details: [] } }), { status: 503 }),
    );
    render(withQuery(<ServiceList selection={null} onSelect={() => {}} />));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("store_unavailable"));
  });
});

describe("PathList and InspectPanel", () => {
  it("selects a path and reports its index", () => {
    const paths = pathsFromFixStep(PLAN, 1);
    const onSelect = vi.fn();
    render(<PathList paths={paths} selected={null} onSelect={onSelect} collapsed={false} />);
    fireEvent.click(screen.getByRole("button", { name: /web/ }));
    expect(onSelect).toHaveBeenCalledWith(0);
    expect(screen.getByText("web → a@1 → lodash@4.17.15")).toBeInTheDocument();
  });

  it("lists node properties and provenance", () => {
    render(
      <InspectPanel
        node={{ id: "svc:web", kind: "service", label: "web", affected: false, props: { name: "web", ecosystem: "npm" } }}
        provenance={{ sha256: "abc", source_file: "package-lock.json" }}
      />,
    );
    const terms = screen.getAllByRole("term").map((t) => t.textContent);
    expect(terms).toEqual(["name", "ecosystem", "sha256", "source_file"]);
  });
});

describe("FixPlanPanel", () => {
  it("renders steps, the disclaimer, and selects a step", () => {
    const onSelect = vi.fn();
    render(<FixPlanPanel plan={PLAN} selectedRank={null} onSelect={onSelect} />);
    expect(screen.getByText("This plan is greedy.")).toBeInTheDocument();
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: /lodash/ }));
    expect(onSelect).toHaveBeenCalledWith(1);
  });

  it("step paths mark the upgraded version as affected", () => {
    const paths = pathsFromFixStep(PLAN, 1);
    expect(paths).toHaveLength(1);
    expect(paths[0].affectedEnd).toBe(true);
    expect(pathsFromFixStep(PLAN, 99)).toEqual([]);
  });
});

describe("pathsFromAdvisory", () => {
  it("tags shortest and extra paths with the advisory", () => {
    const sp = PLAN.steps[0].services[0].removed_path;
    const paths = pathsFromAdvisory({
      advisory: {
        id: "ADV-1",
        summary: "s",
        severity: "HIGH",
        published: null,
        modified: "m",
        aliases: [],
        source_file: "f",
        sha256: "h",
        imported_at: "t",
      },
      fixed_versions: {},
      exposed_services: [
        {
          service: "web",
          affected: { ecosystem: "npm", name: "lodash", version: "4.17.15" },
          scope: "transitive",
          shortest_path: sp,
          extra_paths: [sp],
          paths_truncated: false,
        },
      ],
    });
    expect(paths.map((p) => [p.shortest, p.advisoryId, p.severity])).toEqual([
      [true, "ADV-1", "HIGH"],
      [false, "ADV-1", "HIGH"],
    ]);
  });
});

describe("Overlap views", () => {
  it("lists shared advisories with their services, most services first", async () => {
    const { SharedExposureView } = await import("./Overlap");
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          min_services: 2,
          entries: [
            {
              advisory_id: "ADV-9",
              summary: "shared thing",
              severity: "HIGH",
              service_count: 2,
              services: [
                { service: "a", path_length: 1, package: { ecosystem: "npm", name: "x", version: "1" } },
                { service: "b", path_length: 3, package: { ecosystem: "npm", name: "x", version: "1" } },
              ],
            },
          ],
        }),
        { status: 200 },
      ),
    );
    const onSelect = vi.fn();
    render(withQuery(<SharedExposureView filters={NO_FILTERS} onFiltersChange={() => {}} onSelectAdvisory={onSelect} />));
    const link = await screen.findByRole("button", { name: "ADV-9" });
    expect(screen.getByText("(3 hops)")).toBeInTheDocument();
    fireEvent.click(link);
    expect(onSelect).toHaveBeenCalledWith("ADV-9");
  });

  it("shows the Jaccard similarity and the three sets", async () => {
    const { CompareView } = await import("./Overlap");
    const v = (name: string) => ({ ecosystem: "npm", name, version: "1" });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ a: "a", b: "b", jaccard: 0.333, shared: [v("s")], only_a: [v("x")], only_b: [v("y")] }), {
        status: 200,
      }),
    );
    render(withQuery(<CompareView services={["a", "b"]} />));
    expect(await screen.findByText("0.333")).toBeInTheDocument();
    expect(screen.getByText("s@1")).toBeInTheDocument();
    expect(screen.getByText("y@1")).toBeInTheDocument();
  });
});
