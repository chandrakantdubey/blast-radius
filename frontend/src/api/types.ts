// Mirrors backend/src/blast_radius/api/models.py. Keep in sync.
export type Severity = "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | "UNKNOWN";
export type Scope = "direct" | "transitive";

export interface ApiErrorBody {
  code: string;
  message: string;
  details: Record<string, string>[];
}

export interface PathNode {
  label: "Service" | "PackageVersion";
  name: string;
  version: string | null;
  ecosystem: string | null;
}

export interface ExposurePath {
  length: number;
  nodes: PathNode[];
}

export interface AffectedVersion {
  ecosystem: string;
  name: string;
  version: string;
}

export interface ServiceExposure {
  service: string;
  affected: AffectedVersion;
  scope: Scope;
  shortest_path: ExposurePath;
  extra_paths: ExposurePath[];
  paths_truncated: boolean;
}

export interface AdvisorySummary {
  id: string;
  summary: string;
  severity: Severity;
  published: string | null;
  modified: string;
  aliases: string[];
  source_file: string;
  sha256: string;
  imported_at: string;
}

export interface AdvisoryExposureResponse {
  advisory: AdvisorySummary;
  exposed_services: ServiceExposure[];
  fixed_versions: Record<string, string[]>;
}

export interface ServiceExposureEntry {
  advisory_id: string;
  summary: string;
  severity: Severity;
  affected: AffectedVersion;
  scope: Scope;
  shortest_path: ExposurePath;
  fixed_versions: string[];
}

export interface ServiceExposureResponse {
  service: string;
  entries: ServiceExposureEntry[];
}

export interface ServiceInfo {
  name: string;
  format: string;
  ecosystem: string;
  source_file: string;
  sha256: string;
  imported_at: string;
  package_version_count: number;
  direct_count: number;
  exposure_count: number;
}

export interface FixStepService {
  service: string;
  scope: Scope;
  removed_path: ExposurePath;
}

export interface FixStep {
  rank: number;
  ecosystem: string;
  package: string;
  from_version: string;
  to_version: string;
  services: FixStepService[];
  advisories_cleared: string[];
  cleared_pairs: number;
  remaining_pairs: number;
}

export interface UnfixableExposure {
  service: string;
  advisory_id: string;
  affected: AffectedVersion;
  reason: "no_fixed_version" | "no_compatible_target";
}

export interface FixPlanResponse {
  scope: string;
  total_pairs: number;
  steps: FixStep[];
  unfixable: UnfixableExposure[];
  remaining_pairs: number;
  disclaimer: string;
}

export interface SearchHit {
  type: "advisory" | "package";
  id: string;
  name: string | null;
  ecosystem: string | null;
  summary: string | null;
  score: number;
}

export interface SearchResponse {
  query: string;
  hits: SearchHit[];
}

export interface PackageExposureResponse {
  package: Record<string, string>;
  advisories: AdvisoryExposureResponse[];
}

export interface StatsResponse {
  nodes: Record<string, number>;
  relationships: Record<string, number>;
  total_nodes: number;
  total_relationships: number;
}

export interface HealthResponse {
  status: "ok";
  version: string;
  relate_version: string;
  store: string;
  read_only: boolean;
}

export interface ImportResult {
  service: string;
  sha256: string;
  unchanged: boolean;
  package_versions: number;
  package_versions_created: number;
  direct_dependencies: number;
  advisory_matches: number;
  unmatched: Record<string, string>[];
}

export interface SharedService {
  service: string;
  path_length: number;
  package: AffectedVersion;
}

export interface SharedExposureEntry {
  advisory_id: string;
  summary: string;
  severity: Severity;
  service_count: number;
  services: SharedService[];
}

export interface SharedExposureResponse {
  min_services: number;
  entries: SharedExposureEntry[];
}

export interface ComparisonResponse {
  a: string;
  b: string;
  jaccard: number;
  shared: AffectedVersion[];
  only_a: AffectedVersion[];
  only_b: AffectedVersion[];
}
