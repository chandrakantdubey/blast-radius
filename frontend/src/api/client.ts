import type {
  AdvisoryExposureResponse,
  AdvisorySummary,
  ApiErrorBody,
  ComparisonResponse,
  FixPlanResponse,
  HealthResponse,
  ImportResult,
  PackageExposureResponse,
  SearchResponse,
  ServiceExposureResponse,
  ServiceInfo,
  SharedExposureResponse,
  StatsResponse,
} from "./types";

export type LockFormat = "npm" | "pip" | "cargo" | "uv" | "poetry";

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly details: Record<string, string>[];
  constructor(status: number, body: ApiErrorBody) {
    super(body.message);
    this.code = body.code;
    this.status = status;
    this.details = body.details ?? [];
  }
}

async function get<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, { ...init, headers: { Accept: "application/json", ...(init?.headers ?? {}) } });
  } catch {
    throw new ApiError(0, { code: "network_error", message: "The API is not reachable.", details: [] });
  }
  if (!res.ok) {
    let body: ApiErrorBody = { code: `http_${res.status}`, message: res.statusText, details: [] };
    try {
      const parsed = (await res.json()) as { error?: ApiErrorBody };
      if (parsed.error) body = parsed.error;
    } catch {
      // Non-JSON error body: keep the HTTP status.
    }
    throw new ApiError(res.status, body);
  }
  return (await res.json()) as T;
}

const enc = encodeURIComponent;

export const api = {
  health: () => get<HealthResponse>("/api/health"),
  stats: () => get<StatsResponse>("/api/stats"),
  services: () => get<ServiceInfo[]>("/api/services"),
  serviceExposures: (name: string) => get<ServiceExposureResponse>(`/api/services/${enc(name)}/exposures`),
  advisories: (limit = 200) => get<AdvisorySummary[]>(`/api/advisories?exposed_only=true&limit=${limit}`),
  advisoryExposure: (id: string, paths: "shortest" | "all" = "all") =>
    get<AdvisoryExposureResponse>(`/api/advisories/${enc(id)}/exposure?paths=${paths}&max_paths_per_service=5`),
  packageExposure: (ecosystem: string, name: string) =>
    get<PackageExposureResponse>(`/api/packages/${enc(ecosystem)}/${name.split("/").map(enc).join("/")}/exposure`),
  search: (q: string) => get<SearchResponse>(`/api/search?q=${enc(q)}&limit=20`),
  sharedExposure: (minServices: number) =>
    get<SharedExposureResponse>(`/api/shared-exposure?min_services=${minServices}&limit=500`),
  compare: (a: string, b: string) => get<ComparisonResponse>(`/api/compare?a=${enc(a)}&b=${enc(b)}`),
  importLockfile: (service: string, format: LockFormat, fileName: string, body: ArrayBuffer) =>
    get<ImportResult>(`/api/services/${enc(service)}/lockfile?format=${format}&filename=${enc(fileName)}`, {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream" },
      body,
    }),
  fixPlan: (service?: string) => get<FixPlanResponse>(service ? `/api/fix-plan?service=${enc(service)}` : "/api/fix-plan"),
};
