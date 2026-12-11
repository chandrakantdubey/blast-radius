"""Pydantic request and response models (design: Pydantic models)."""
from typing import Literal

from pydantic import BaseModel

Severity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"]
Ecosystem = Literal["npm", "PyPI", "crates.io"]
Scope = Literal["direct", "transitive"]
SERVICE_NAME = r"^[A-Za-z0-9._-]{1,64}$"


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[dict[str, str]] = []


class ErrorResponse(BaseModel):
    error: ErrorBody


class PathNode(BaseModel):
    label: Literal["Service", "PackageVersion"]
    name: str
    version: str | None = None
    ecosystem: str | None = None


class ExposurePath(BaseModel):
    length: int  # relationship count, Service -> ... -> affected version
    nodes: list[PathNode]  # first is the Service


class AffectedVersion(BaseModel):
    ecosystem: Ecosystem
    name: str
    version: str


class ServiceExposure(BaseModel):
    service: str
    affected: AffectedVersion
    scope: Scope
    shortest_path: ExposurePath
    extra_paths: list[ExposurePath] = []
    paths_truncated: bool = False


class AdvisorySummary(BaseModel):
    id: str
    summary: str
    severity: Severity
    published: str | None
    modified: str
    aliases: list[str] = []
    source_file: str
    sha256: str
    imported_at: str  # Provenance


class AdvisoryExposureResponse(BaseModel):
    advisory: AdvisorySummary
    exposed_services: list[ServiceExposure]
    fixed_versions: dict[str, list[str]]  # "ecosystem:name" -> fixed versions


class PackageExposureResponse(BaseModel):
    package: dict[str, str]
    advisories: list[AdvisoryExposureResponse]


class ServiceExposureEntry(BaseModel):
    advisory_id: str
    summary: str
    severity: Severity
    affected: AffectedVersion
    scope: Scope
    shortest_path: ExposurePath
    fixed_versions: list[str]


class ServiceExposureResponse(BaseModel):
    service: str
    entries: list[ServiceExposureEntry]  # sorted: severity, path length, advisory id


class ServiceInfo(BaseModel):
    name: str
    format: str
    ecosystem: Ecosystem
    source_file: str
    sha256: str
    imported_at: str
    package_version_count: int
    direct_count: int
    exposure_count: int


class FixStepService(BaseModel):
    service: str
    scope: Scope
    removed_path: ExposurePath


class FixStep(BaseModel):
    rank: int
    ecosystem: Ecosystem
    package: str
    from_version: str
    to_version: str
    services: list[FixStepService]
    advisories_cleared: list[str]
    cleared_pairs: int
    remaining_pairs: int


class UnfixableExposure(BaseModel):
    service: str
    advisory_id: str
    affected: AffectedVersion
    reason: Literal["no_fixed_version", "no_compatible_target"]


class FixPlanResponse(BaseModel):
    scope: str  # "all" or the service name
    total_pairs: int
    steps: list[FixStep]
    unfixable: list[UnfixableExposure]
    remaining_pairs: int
    disclaimer: str


class SearchHit(BaseModel):
    type: Literal["advisory", "package"]
    id: str  # advisory id, or "ecosystem:name"
    name: str | None = None
    ecosystem: str | None = None
    summary: str | None = None
    score: float


class SearchResponse(BaseModel):
    query: str
    hits: list[SearchHit]


class ImportResult(BaseModel):
    service: str
    sha256: str
    unchanged: bool
    package_versions: int
    package_versions_created: int
    direct_dependencies: int
    advisory_matches: int
    unmatched: list[dict[str, str]] = []


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str
    relate_version: str
    store: str  # file name only, never the full path
    read_only: bool


class StatsResponse(BaseModel):
    """Counts computed from the Store (Requirement 15.9)."""

    nodes: dict[str, int]
    relationships: dict[str, int]
    total_nodes: int
    total_relationships: int
