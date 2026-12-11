import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ImportForm, guessFormat } from "./ImportForm";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const wrap = (ui: React.ReactNode) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>
);

describe("ImportForm", () => {
  it("guesses the format from the file name", () => {
    expect(guessFormat("package-lock.json")).toBe("npm");
    expect(guessFormat("requirements.txt")).toBe("pip");
    expect(guessFormat("Cargo.lock")).toBe("cargo");
    expect(guessFormat("uv.lock")).toBe("uv");
    expect(guessFormat("poetry.lock")).toBe("poetry");
    expect(guessFormat("yarn.lock")).toBeNull();
  });

  it("explains read-only mode instead of showing the form", () => {
    render(wrap(<ImportForm readOnly onImported={() => {}} />));
    expect(screen.getByText(/store is open read-only/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Import" })).toBeNull();
  });

  it("rejects an invalid service name without calling the API", () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    render(wrap(<ImportForm readOnly={false} onImported={() => {}} />));
    fireEvent.change(screen.getByLabelText("Service name"), { target: { value: "bad name" } });
    fireEvent.click(screen.getByRole("button", { name: "Import" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Service name");
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("posts the file as octet-stream and reports the result", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          service: "my-api",
          sha256: "x",
          unchanged: false,
          package_versions: 3,
          package_versions_created: 3,
          direct_dependencies: 3,
          advisory_matches: 2,
          unmatched: [],
        }),
        { status: 200 },
      ),
    );
    const onImported = vi.fn();
    render(wrap(<ImportForm readOnly={false} onImported={onImported} />));
    fireEvent.change(screen.getByLabelText("Service name"), { target: { value: "my-api" } });
    const file = new File(["django==3.1.12\n"], "requirements.txt");
    fireEvent.change(screen.getByLabelText("Lockfile"), { target: { files: [file] } });
    expect(screen.getByLabelText("Format")).toHaveValue("pip");
    fireEvent.click(screen.getByRole("button", { name: "Import" }));
    await waitFor(() => expect(onImported).toHaveBeenCalledWith("my-api"));
    const [url, init] = fetchSpy.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/services/my-api/lockfile?format=pip&filename=requirements.txt");
    expect(init.method).toBe("POST");
    expect((init.headers as Record<string, string>)["Content-Type"]).toBe("application/octet-stream");
    expect(screen.getByRole("status")).toHaveTextContent("2 advisory matches");
  });
});
