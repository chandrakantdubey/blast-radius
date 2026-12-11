# Requirements Document

## Introduction

Blast Radius is a local-first dependency exposure and remediation-planning tool built for the Relate by Neo4j Hackathon (theme "Context, connected"). When a package vulnerability is published, a team that owns several services needs to know which services are exposed, through which transitive dependency path, and which smallest set of upgrades clears the most exposure. Flat scanner lists do not show paths or shared exposure. Blast Radius stores lockfile dependency graphs and real OSV advisories in a single-file Relate store (`.rl`) and answers those questions with Cypher.

Target users are engineers, platform teams, and security teams that own multiple repositories, and judges who evaluate a demo.

Constraints that apply to every requirement:

- All graph reads and writes execute as Cypher on Relate. No substitute graph engine (NetworkX, SQLite, or similar) is used for graph storage or traversal.
- No LLM and no paid API is required to build, run, or demo the product. AI features are out of scope for P0 and P1.
- Build window is about 16 hours. The submission deadline is 2026-12-12 07:30 IST.
- Target environment: Fedora Linux, 8 GB RAM, no GPU, Python 3.12 via uv, Node 22.

### Priority Legend

- **P0**: Essential. The submission is not viable without it. The P0 set is sized to fit about 10 of the 16 build hours.
- **P1**: Competitive. Built after all P0 items pass.
- **P2**: Optional. Built only if time remains.

### Scope Decisions

- Lockfile formats: P0 covers npm `package-lock.json` (v2 and v3) and Python `requirements.txt` with pinned versions. P1 covers Cargo `Cargo.lock`. P2 covers `uv.lock` and `poetry.lock`.
- Advisory ecosystems: P0 covers npm and PyPI. P1 covers crates.io.
- Out of scope: reachability analysis, automatic pull requests, LLM features, authentication and multi-user access, remote or hosted deployment, and live OSV network calls at runtime.

## Glossary

- **Blast_Radius**: The whole product, consisting of the Backend, Frontend, Repository_Layer, and Demo_Store.
- **Backend**: The single FastAPI process that serves the REST_API and the built Frontend.
- **Frontend**: The web UI, built with a JavaScript framework and Cytoscape.js, served as static files by the Backend.
- **REST_API**: The HTTP JSON interface exposed by the Backend under the `/api` path prefix.
- **Relate**: The Relate embedded graph database (Python package `relate-db`, version 1.6.0) that runs Cypher against a single `.rl` file.
- **Store**: A single Relate `.rl` file holding all graph data.
- **Demo_Store**: The Store committed to the repository, pre-seeded with real data.
- **Repository_Layer**: The Python module that owns the only Relate connection and the dedicated database thread, and exposes all graph operations as functions that take parameters.
- **DB_Thread**: The single thread in the Backend process that creates and uses the Relate connection.
- **Ingest_Pipeline**: The code that parses and validates input files and writes nodes and relationships to the Store.
- **Lockfile**: A dependency resolution file of one of the supported formats (npm package-lock.json, Python requirements.txt, Cargo.lock, uv.lock, poetry.lock).
- **Service**: A node representing one software project, identified by a unique name.
- **Package**: A node representing a library, identified by the pair (name, ecosystem).
- **PackageVersion**: A node representing one concrete version of a Package.
- **Advisory**: A node representing one OSV vulnerability record, identified by its OSV id.
- **OSV_Snapshot**: The cached set of OSV advisory JSON files committed in the repository for offline use.
- **Direct_Dependency**: A PackageVersion that a Service declares itself.
- **Transitive_Dependency**: A PackageVersion reachable from a Direct_Dependency through one or more DEPENDS_ON relationships.
- **Exposure**: The fact that a Service reaches an affected PackageVersion through the dependency graph.
- **Exposure_Path**: An ordered sequence of nodes from a Service through a Direct_Dependency to the affected PackageVersion.
- **Fix_Plan**: An ordered list of version bumps of affected PackageVersions computed by the greedy algorithm, each with the Advisories it clears and the Exposure_Paths it removes. A bump is a direct upgrade when the affected package is a Direct_Dependency of a Service, and a pin or override of that package when it is transitive. Upgrading a parent package to stop it pulling in the affected package is out of scope.
- **Severity**: The qualitative rating (CRITICAL, HIGH, MEDIUM, LOW, UNKNOWN) read from `database_specific.severity` of the OSV record. No CVSS vector is computed. Records without that field have Severity UNKNOWN.
- **Version_Evaluator**: The deterministic code that decides whether a version string lies inside an OSV affected range, for the semver and PEP 440 ecosystems.
- **Provenance**: Properties recording the source file name, sha256 digest, and import timestamp for ingested data.
- **Seed_Projects**: The 4 to 6 permissively licensed public open-source projects whose Lockfiles populate the Demo_Store.
- **Demo_Mode**: The Frontend state in which the Backend is started on the Demo_Store and the UI loads without any user import.
- **Hackathon_Rules**: The official rules at https://relate.devpost.com/rules.

## Requirements

### Requirement 1: Ingest npm and Python lockfiles (P0)

**User Story:** As an engineer, I want to ingest npm and Python lockfiles from several services, so that the graph reflects what each service actually installs.

#### Acceptance Criteria

1. WHEN a valid npm `package-lock.json` with `lockfileVersion` 2 or 3 is submitted for a Service, THE Ingest_Pipeline SHALL create one PackageVersion per distinct (name, version) among the `packages` map entries, excluding the root entry `""` and entries with `link: true` or without a `version`, and one DEPENDS_ON relationship per resolved dependency edge. The root entry supplies the Service's direct dependency list.
2. WHEN a valid `requirements.txt` containing `name==version` pins is submitted for a Service, THE Ingest_Pipeline SHALL create one PackageVersion per pinned line and one USES_VERSION relationship from the Service to each of them.
3. WHEN a Lockfile is ingested, THE Ingest_Pipeline SHALL mark each dependency relationship from a Service as scope `direct` and each relationship between PackageVersions as scope `transitive`.
4. WHEN a Lockfile is ingested, THE Ingest_Pipeline SHALL store the source file name, the sha256 digest of the file bytes, and the import timestamp on the Service node as Provenance.
5. WHEN the same Lockfile bytes are ingested a second time for the same Service, THE Ingest_Pipeline SHALL leave the node count and relationship count of the Store unchanged.
6. WHEN a changed Lockfile is ingested for an existing Service, THE Ingest_Pipeline SHALL replace the dependency relationships of that Service with those of the new file in one transaction.
7. IF a submitted file is not valid JSON, has an unsupported `lockfileVersion`, lacks the `packages` map, or contains a `requirements.txt` line that is neither a pin, a comment, nor blank, THEN THE Ingest_Pipeline SHALL reject the file, report the file name, the line or JSON path of the first error, and a reason, and write nothing to the Store.
8. IF a submitted file exceeds 5 MiB, THEN THE REST_API SHALL respond with HTTP 413 before parsing the content.
9. THE Ingest_Pipeline SHALL accept npm packages that resolve to different versions under nested `node_modules` paths as distinct PackageVersion nodes.
10. THE Ingest_Pipeline SHALL associate exactly one Lockfile with each Service. A repository with several Lockfiles is ingested as several Services.

### Requirement 2: Ingest Cargo.lock (P1)

**User Story:** As a Rust engineer, I want to ingest Cargo.lock files, so that my services appear in the same graph as the npm and Python services.

#### Acceptance Criteria

1. WHEN a valid `Cargo.lock` is submitted for a Service, THE Ingest_Pipeline SHALL create one PackageVersion with ecosystem `crates.io` per `[[package]]` entry and one DEPENDS_ON relationship per entry in each `dependencies` list.
2. IF a `[[package]]` entry in a `Cargo.lock` lacks `name` or `version`, THEN THE Ingest_Pipeline SHALL reject the file and report the index of the entry.
3. WHEN a `Cargo.lock` is ingested, THE Ingest_Pipeline SHALL apply the Provenance and idempotence behavior defined in Requirement 1.

### Requirement 3: Ingest uv.lock and poetry.lock (P2)

**User Story:** As a Python engineer using uv or Poetry, I want to ingest `uv.lock` and `poetry.lock`, so that I do not need to export a `requirements.txt`.

#### Acceptance Criteria

1. WHEN a valid `uv.lock` or `poetry.lock` is submitted for a Service, THE Ingest_Pipeline SHALL create PackageVersion nodes and transitive DEPENDS_ON relationships for every locked package with ecosystem `PyPI`.
2. IF a `uv.lock` or `poetry.lock` is not valid TOML, THEN THE Ingest_Pipeline SHALL reject the file and report the line of the parse error.

### Requirement 4: Ingest OSV advisories and match by range (P0)

**User Story:** As a security engineer, I want real OSV advisories matched to package versions by affected range, so that exposure results are correct and reproducible offline.

#### Acceptance Criteria

1. THE Blast_Radius repository SHALL contain an OSV_Snapshot of OSV JSON files for the npm and PyPI packages that appear in the Seed_Projects, together with a manifest recording the retrieval date, source URL, and sha256 of each file.
2. WHEN the advisory import command runs, THE Ingest_Pipeline SHALL validate each OSV file against the required OSV schema fields (`id`, `modified`, `affected`) and create one Advisory node per valid file with its id, summary, Severity, published date, and Provenance.
3. WHEN an Advisory is imported, THE Ingest_Pipeline SHALL create an AFFECTS relationship to each Package it names and store the affected ranges and the fixed versions on that relationship.
4. WHEN the Version_Evaluator is given an OSV `SEMVER` or `ECOSYSTEM` range event list and a version for an npm package, THE Version_Evaluator SHALL return the same result as the semver ordering rules for `introduced`, `fixed`, and `last_affected` events.
5. WHEN the Version_Evaluator is given an OSV range event list and a version for a PyPI package, THE Version_Evaluator SHALL return the same result as PEP 440 ordering.
6. WHEN advisories are matched, THE Ingest_Pipeline SHALL create an AFFECTS relationship from the Advisory to every PackageVersion that the Version_Evaluator places inside an affected range, or inside an explicit `versions` list.
7. IF an OSV file fails schema validation, THEN THE Ingest_Pipeline SHALL skip that file, report its name and the failing field, and continue with the remaining files.
8. IF the Version_Evaluator receives a version string it cannot parse, THEN THE Version_Evaluator SHALL report that PackageVersion as `unmatched` with a reason and SHALL NOT create an AFFECTS relationship for it.
9. WHEN the advisory import command runs a second time on the same OSV_Snapshot, THE Ingest_Pipeline SHALL leave the node count and relationship count of the Store unchanged.
10. THE Blast_Radius repository SHALL document in `THIRD_PARTY_NOTICES` the OSV data source, its CC-BY 4.0 license for GitHub Advisory Database records, and the attribution text.

### Requirement 5: Match crates.io advisories (P1)

**User Story:** As a Rust engineer, I want crates.io advisories matched in the same way, so that Cargo services show exposure.

#### Acceptance Criteria

1. WHERE crates.io support is enabled, THE Version_Evaluator SHALL evaluate OSV ranges for crates.io packages using semver ordering.
2. WHERE crates.io support is enabled, THE OSV_Snapshot SHALL include advisories for the crates.io packages that appear in the Seed_Projects.

### Requirement 6: Graph data model, constraints, and indexes (P0)

**User Story:** As a developer extending the product, I want a defined graph model with constraints and indexes, so that imports are safe to repeat and queries are fast.

#### Acceptance Criteria

1. THE Store SHALL contain node labels `Service`, `Package`, `PackageVersion`, and `Advisory`.
2. THE Store SHALL contain relationship types `DEPENDS_ON` (PackageVersion to PackageVersion, with properties `scope` and `via`, where `via` is the name of the owning Service), `USES_VERSION` (Service to PackageVersion, with property `scope` equal to `direct` and property `via` equal to the Service name), `RESOLVES_TO` (PackageVersion to Package), and `AFFECTS` (Advisory to Package and Advisory to PackageVersion).
3. THE Store SHALL enforce uniqueness constraints on `Service.name`, `Package.(ecosystem, name)`, `PackageVersion.(ecosystem, name, version)`, and `Advisory.id`, and on the derived single-property `key` of `Package` and `PackageVersion`, which all hot-path lookups use.
4. WHEN a write to a constrained key conflicts with an existing node, THE Ingest_Pipeline SHALL use `MERGE` so that no duplicate node is created and no constraint violation reaches the caller.
5. THE Store SHALL contain a full-text index over `Advisory.summary`, `Advisory.id`, and `Package.name`.
6. THE Ingest_Pipeline SHALL create constraints and indexes with an idempotent schema-setup step that succeeds when run on an already initialized Store.
7. THE Repository_Layer SHALL pass every user-supplied value to Relate as a Cypher parameter and SHALL NOT concatenate user input into Cypher text.
8. THE Blast_Radius repository SHALL include a data model document listing every label, relationship type, property, and constraint.

### Requirement 7: Exposure query for an advisory or package (P0)

**User Story:** As a security engineer, I want to see which services are exposed to an advisory and through which dependency paths, so that I can judge the blast radius.

#### Acceptance Criteria

1. WHEN an Advisory id is requested, THE REST_API SHALL return every Service that reaches an affected PackageVersion, with the shortest Exposure_Path for each Service.
2. WHEN the request includes `paths=all`, THE REST_API SHALL return additional Exposure_Paths per Service, bounded by `max_depth` (default 8, maximum 12) and `max_paths_per_service` (default 5, maximum 20).
3. WHEN a Package name and ecosystem are requested, THE REST_API SHALL return the Exposure results for all Advisories that affect that Package.
4. THE Repository_Layer SHALL return only acyclic Exposure_Paths, with no node appearing twice in one path.
5. IF a requested Advisory id or Package does not exist, THEN THE REST_API SHALL respond with HTTP 404 and an error body containing a machine-readable code.
6. IF a `max_depth` or `max_paths_per_service` value is outside its allowed range, THEN THE REST_API SHALL respond with HTTP 422.
7. WHEN the Demo_Store is queried for any Advisory, THE REST_API SHALL respond within 1 second at the 95th percentile on the target environment.
8. WHEN a dependency cycle exists in the ingested graph, THE REST_API SHALL return a result for the exposure query without error or non-termination.

### Requirement 8: Service exposure view (P0)

**User Story:** As a service owner, I want to see every exposure of my service ranked by severity, so that I can triage my own repository.

#### Acceptance Criteria

1. WHEN a Service name is requested, THE REST_API SHALL return every Advisory that affects any PackageVersion reachable from that Service.
2. THE REST_API SHALL order the service view by Severity from CRITICAL to UNKNOWN, then by shortest path length ascending, then by Advisory id ascending.
3. WHEN a service view entry is returned, THE REST_API SHALL include the Advisory id, summary, Severity, affected PackageVersion, whether the exposure is direct or transitive, the shortest Exposure_Path, and the fixed versions listed in the Advisory.
4. IF a requested Service does not exist, THEN THE REST_API SHALL respond with HTTP 404 and an error body containing a machine-readable code.
5. WHEN a Service has no exposure, THE REST_API SHALL return an empty list with HTTP 200.

### Requirement 9: Greedy fix plan (P0)

**User Story:** As a platform engineer, I want a plan of the fewest direct-dependency upgrades that clears the most advisories, so that I can fix many services with little work.

#### Acceptance Criteria

1. WHEN a Fix_Plan is requested, THE REST_API SHALL compute it from the exposure data in the Store using the greedy rule: repeatedly choose the version bump of an affected PackageVersion (a direct upgrade or a transitive pin) that clears the largest number of not-yet-cleared (Service, Advisory) exposure pairs, breaking ties by Package name ascending.
2. THE Fix_Plan SHALL propose as the target version of each upgrade the lowest version that appears as a fixed version in the Advisory data of the Store for that Package and that lies outside every affected range of the Advisories the upgrade clears.
3. WHEN a Fix_Plan step is returned, THE REST_API SHALL include the bumped Package, its scope (`direct` or `transitive`) per Service, the current version, the target version, the Services it affects, the Advisories it clears, and the Exposure_Paths it removes.
4. THE Fix_Plan SHALL list the count of remaining uncleared (Service, Advisory) pairs after each step and after the final step.
5. IF an exposure has no fixed version in the Advisory data, THEN THE Fix_Plan SHALL list that exposure under a separate `unfixable` section and SHALL exclude it from the greedy steps.
6. THE Fix_Plan SHALL state in its response that it does not verify that the target version is compatible with the declared version ranges of the Service.
7. WHEN the same Store content and the same request parameters are given twice, THE REST_API SHALL return byte-identical Fix_Plan JSON.
8. WHERE a request names a single Service, THE REST_API SHALL compute the Fix_Plan for that Service only.
9. WHEN a Fix_Plan is requested on the Demo_Store, THE REST_API SHALL respond within 2 seconds at the 95th percentile on the target environment.

### Requirement 10: Shared exposure view (P1)

**User Story:** As a security lead, I want to find the advisories and packages that many services share, so that I can see systemic exposure.

#### Acceptance Criteria

1. WHEN the shared exposure view is requested, THE REST_API SHALL return Advisories ordered by the number of exposed Services descending, then by Advisory id ascending.
2. WHERE the request sets `min_services` to an integer N, THE REST_API SHALL return only Advisories that expose at least N Services.
3. WHEN a shared exposure entry is returned, THE REST_API SHALL include the exposed Service names and the Package through which each Service is exposed.
4. IF `min_services` is less than 1, THEN THE REST_API SHALL respond with HTTP 422.

### Requirement 11: Full-text search (P0)

**User Story:** As an analyst, I want to search advisories and packages by text, so that I can start an investigation from a CVE id, a keyword, or a package name.

#### Acceptance Criteria

1. WHEN a search query of 2 to 200 characters is submitted, THE REST_API SHALL execute the Relate full-text search `MATCH (n:Label) SEARCH n IN (FULLTEXT INDEX name FOR $q LIMIT k) SCORE AS s` against the Advisory and Package indexes and return results ordered by score descending.
2. THE REST_API SHALL limit search results to `limit` entries, with a default of 20 and a maximum of 50.
3. WHEN a search result is returned, THE REST_API SHALL include the entity type, id or name, summary where available, and score.
4. IF the search query is shorter than 2 characters or longer than 200 characters, THEN THE REST_API SHALL respond with HTTP 422.
5. IF a search query contains characters that are special to the full-text query syntax, THEN THE REST_API SHALL pass the text as a parameter and SHALL return either results or an HTTP 422 error body, and SHALL NOT return HTTP 500.

### Requirement 12: Service dependency comparison (P2)

**User Story:** As an architect, I want to compare the dependency overlap of two services, so that I can see what they share.

#### Acceptance Criteria

1. WHEN two distinct Service names are requested, THE REST_API SHALL return the PackageVersions reachable from both Services, the PackageVersions reachable from only the first, and the PackageVersions reachable from only the second.
2. WHEN a comparison result is returned, THE REST_API SHALL include the Jaccard similarity of the two reachable PackageVersion sets, rounded to 3 decimal places.
3. IF either Service name does not exist or the two names are equal, THEN THE REST_API SHALL respond with HTTP 404 or HTTP 422 respectively.

### Requirement 13: Persistent demo store and seed tooling (P0)

**User Story:** As a judge, I want a committed, persistent, inspectable Relate store with real data, so that I can verify the graph without running imports.

#### Acceptance Criteria

1. THE Blast_Radius repository SHALL contain the Demo_Store as a single `.rl` file under `data/`.
2. THE Demo_Store SHALL contain Services built from the Lockfiles of 4 to 6 Seed_Projects, each licensed under MIT, Apache-2.0, BSD, or ISC.
3. THE Blast_Radius repository SHALL contain the Seed_Project Lockfiles, and a document listing for each one the project name, source URL, commit sha, license, and retrieval date.
4. THE Demo_Store SHALL contain at least 2,000 PackageVersion nodes, at least 10 Advisory nodes with at least one Exposure, and at least 2 Advisories that expose 2 or more Services.
5. WHEN the reset command runs, THE Blast_Radius tooling SHALL delete the target Store file and create an empty initialized Store.
6. WHEN the reseed command runs, THE Blast_Radius tooling SHALL rebuild the Store from the committed Lockfiles and OSV_Snapshot without network access.
7. WHEN the reseed command runs twice on a clean checkout, THE Blast_Radius tooling SHALL produce Stores whose node counts, relationship counts, and sorted node-property dumps are identical.
8. THE Blast_Radius repository SHALL document at least 3 Cypher queries that a judge can run against the Demo_Store, with the Relate command or Python snippet needed to run them.
9. IF the Store file is missing or unreadable when the Backend starts, THEN THE Backend SHALL exit with a non-zero status and a message naming the file path and the reseed command.

### Requirement 14: Single-thread repository layer (P0)

**User Story:** As a maintainer, I want all database access to go through one thread behind a repository layer, so that Relate's single-writer and thread-affinity rules are never violated.

#### Acceptance Criteria

1. THE Repository_Layer SHALL create the Relate connection on the DB_Thread and SHALL execute every Cypher statement on the DB_Thread.
2. WHEN a REST_API handler needs graph data, THE Backend SHALL submit the operation to the Repository_Layer and await the result without blocking the event loop.
3. THE Backend SHALL run as one process that holds the only writing connection to the Store.
4. WHEN the Backend receives a shutdown signal, THE Repository_Layer SHALL close the connection and stop the DB_Thread within 5 seconds.
5. IF a Cypher statement raises an error, THEN THE Repository_Layer SHALL roll back the open transaction and return an error to the caller without terminating the DB_Thread.
6. THE Blast_Radius repository SHALL document the single-writer, thread-affinity, and Repository_Layer design in the README or an architecture document.

### Requirement 15: Demo-mode web UI with graph (P0)

**User Story:** As a judge, I want the UI to open in demo mode with search and a graph, so that I can see exposure paths within seconds.

#### Acceptance Criteria

1. WHEN the Backend is started on the Demo_Store and a browser opens the root URL, THE Frontend SHALL display the Service list and a search field without any import action.
2. WHEN a user selects an Advisory from search or from a list, THE Frontend SHALL render a Cytoscape.js graph of the affected Services, the Exposure_Paths, and the affected PackageVersions.
3. WHEN a user selects an Exposure_Path, THE Frontend SHALL highlight its nodes and edges and reduce the emphasis of all other elements.
4. WHEN a user selects a node, THE Frontend SHALL display an inspection panel with the node label and its properties, including Provenance for Services and Advisories.
5. THE Frontend SHALL display a legend that maps node colors and shapes to Service, Package version, and Advisory, and maps edge styles to direct and transitive scope.
6. THE Frontend SHALL display a loading state while a request is pending, an empty state when a result is empty, and an error state with the error code when a request fails.
7. WHEN a graph contains more than 300 elements, THE Frontend SHALL show only the shortest Exposure_Path per Service and offer an action to expand additional paths.
8. THE Frontend SHALL provide a Fix_Plan panel that lists each step with its Advisories cleared, Services affected, and the paths it removes, and highlights those paths on the graph when a step is selected.
9. THE Frontend SHALL contain no metric or counter that is not computed from the Store.
10. WHEN the Demo_Store is loaded, THE Frontend SHALL reach a state in which the Service list is visible within 3 seconds on the target environment.

### Requirement 16: Accessibility, responsiveness, and filters (P1)

**User Story:** As a user with a keyboard or a small screen, I want the UI to be accessible and responsive, so that I can use it without a mouse or a desktop monitor.

#### Acceptance Criteria

1. THE Frontend SHALL allow every interactive control, the search results, the path list, and the Fix_Plan steps to be reached and activated using the Tab, Shift+Tab, Enter, and Space keys.
2. THE Frontend SHALL provide a keyboard-accessible list view of the nodes and paths shown in the graph, so that selection does not depend on pointer input.
3. THE Frontend SHALL display a visible focus indicator on every focused control.
4. THE Frontend SHALL maintain a text contrast ratio of at least 4.5:1 between text and background.
5. WHILE the viewport width is between 360 px and 1920 px, THE Frontend SHALL present all primary functions without horizontal page scrolling.
6. THE Frontend SHALL provide filters for Severity, ecosystem, and scope, and WHEN a filter changes, THE Frontend SHALL update the displayed graph and lists within 500 ms on the Demo_Store.
7. THE Frontend SHALL provide text labels on node colors so that no information is conveyed by color alone.

### Requirement 17: Lockfile import page (P1)

**User Story:** As an engineer, I want to import my own lockfiles through the UI, so that I can try the tool on my services.

#### Acceptance Criteria

1. THE Frontend SHALL provide an import page that accepts a Service name and one Lockfile per submission.
2. WHEN an import succeeds, THE Frontend SHALL display the number of PackageVersions created, the number of Advisory matches, and the sha256 of the file.
3. IF an import is rejected, THEN THE Frontend SHALL display the error list returned by the REST_API, including file name, location, and reason.
4. THE REST_API SHALL validate the Service name against the pattern `^[A-Za-z0-9._-]{1,64}$` and respond with HTTP 422 for non-matching values.
5. WHEN an import of a Lockfile completes, THE Backend SHALL re-run advisory matching for the new PackageVersions against the Advisories already in the Store.
6. WHERE the Backend is started with the `--read-only` option, THE REST_API SHALL respond to every import request with HTTP 403.

### Requirement 18: Secure defaults (P0)

**User Story:** As an operator, I want the application to be safe by default, so that uploads and requests cannot harm the host.

#### Acceptance Criteria

1. THE REST_API SHALL ignore client-supplied file names for any file-system path and SHALL read uploads only from the request body.
2. IF a request parameter, header, or file name contains a path-traversal sequence (`..`, an absolute path, or a null byte), THEN THE REST_API SHALL reject it with HTTP 422 and SHALL NOT access the file system with that value.
3. THE Backend SHALL accept cross-origin requests only from the origins listed in an environment variable, with a default of `http://localhost:5173` and `http://127.0.0.1:8000`.
4. THE Backend SHALL write structured JSON log lines containing timestamp, level, event name, and request id.
5. THE Backend SHALL omit uploaded file content, full file-system paths outside the data directory, and exception stack traces from REST_API responses.
6. THE Backend SHALL strip control characters from user-supplied values before writing them to logs.
7. THE Backend SHALL bind to `127.0.0.1` by default.
8. THE Blast_Radius repository SHALL contain no secrets, API keys, or credentials.

### Requirement 19: Reproducible builds and tests (P0)

**User Story:** As a developer, I want locked toolchains and automated tests, so that the build is reproducible and regressions are caught.

#### Acceptance Criteria

1. THE Blast_Radius repository SHALL pin Python dependencies in `uv.lock` for Python 3.12 and Node dependencies in a lockfile for Node 22.
2. THE Blast_Radius repository SHALL contain pytest unit tests for the Version_Evaluator, Lockfile parsers, and Fix_Plan algorithm.
3. THE Blast_Radius repository SHALL contain pytest integration tests that run against a real Relate Store in a temporary directory, with no mock of Relate.
4. THE integration tests SHALL cover idempotent re-import, uniqueness constraints, and each query in Requirements 7, 8, 9, and 11.
5. THE integration tests SHALL include one test that writes data, terminates the writing process with SIGKILL, reopens the Store in a new process, and verifies that the committed data is present.
6. THE Version_Evaluator tests SHALL include at least 30 version and range cases for npm and at least 30 for PyPI, drawn from the OSV snapshot and the semver and PEP 440 specifications.
7. WHEN a GitHub Actions workflow runs on push or pull request, THE workflow SHALL run backend lint, backend tests, frontend lint, frontend build, and Vitest, and SHALL fail if any step fails.
8. THE Blast_Radius repository SHALL contain Vitest tests for the Frontend data-transformation and filter code.

### Requirement 20: End-to-end test and benchmark (P1)

**User Story:** As a judge, I want an end-to-end browser test and a reproducible benchmark, so that the demo and the performance claims can be trusted.

#### Acceptance Criteria

1. THE Blast_Radius repository SHALL contain a Playwright smoke test that opens the Demo_Mode UI, searches for an Advisory, selects it, and asserts that the graph contains at least one Service node and one highlighted path.
2. THE Blast_Radius repository SHALL contain a benchmark script that runs the exposure query for 20 Advisories on the Demo_Store, with 5 warm-up runs and 30 measured runs each, and prints p50 and p95 latency, the Relate version, and the Python version.
3. THE benchmark script SHALL write its results to a Markdown file, and THE README SHALL cite that file together with the hardware description used.
4. WHEN the benchmark script runs on the same Store and machine twice, THE script SHALL return the same result row counts in both runs.

### Requirement 21: Submission package and compliance (P0)

**User Story:** As a hackathon judge, I want a complete, honest submission package, so that I can evaluate documentation, reproducibility, and compliance.

#### Acceptance Criteria

1. THE Blast_Radius repository SHALL be a public GitHub repository with the topics `relate` and `relate-neo4j-hackathon` set, and the first commit SHALL be dated on or after 2026-11-11.
2. THE README SHALL follow the official hackathon template, including the Store mode (single `.rl` file) and the reason for choosing it, what the graph models, setup steps, and where data lives.
3. THE README SHALL contain setup steps that go from a clean Fedora checkout to a running Demo_Mode UI in at most 6 commands, using `uv` and Node 22.
4. THE README SHALL state that Blast_Radius requires no LLM and no paid API.
5. THE Blast_Radius repository SHALL contain an AI-assisted development disclosure naming each AI tool used and the parts of the project it assisted.
6. THE Blast_Radius repository SHALL contain a `THIRD_PARTY_NOTICES` file listing each third-party library, dataset, and Seed_Project Lockfile source with its license.
7. THE Blast_Radius repository SHALL contain an MIT `LICENSE` file.
8. THE README SHALL list the Relate capabilities used (Cypher queries, uniqueness constraints, full-text search, variable-length paths, persistence in a single file) with the file and function where each is used.
9. THE README SHALL include a "Limitations" section that states that the Fix_Plan is greedy and not provably minimal, does not check version-range compatibility, and covers only advisories in the OSV_Snapshot.
10. THE README SHALL reference a demo video of at most 2 minutes, and THE video SHALL show import or demo-mode load, an exposure path, and a Fix_Plan.
11. THE README SHALL map each claim about the product to the requirement or test that verifies it.

## Definition of Done

A requirement counts as done when all of the following hold:

1. Every acceptance criterion of the requirement is met and verified by an automated test, a benchmark output, or a documented manual check recorded in the repository.
2. All P0 requirements (1, 4, 6, 7, 8, 9, 11, 13, 14, 15, 18, 19, 21) are done before any P1 work starts.
3. On a clean checkout, the documented setup commands start the Backend and Frontend on the Demo_Store without network access and without manual edits.
4. The pytest suite, Vitest suite, lint steps, and frontend build pass locally and in GitHub Actions on the default branch.
5. The reseed command, run twice, yields identical node counts, relationship counts, and property dumps.
6. The committed Demo_Store opens in Relate and answers the documented judge queries.
7. The repository contains the README, `LICENSE`, `THIRD_PARTY_NOTICES`, AI-assisted development disclosure, the Seed_Project provenance document, and the data model document.
8. The repository is public with the required topics, and the demo video of at most 2 minutes is linked, before 2026-12-12 07:30 IST.

### Suggested Time Budget (informational)

| Area | Requirements | Hours |
|---|---|---|
| Graph model, repository layer, ingest (npm, pip) | 1, 6, 14 | 3 |
| OSV snapshot and Version_Evaluator | 4 | 2.5 |
| Queries and fix plan | 7, 8, 9, 11 | 3 |
| Seed data, reseed, Demo_Store | 13 | 1 |
| Frontend core | 15 | 3 |
| Security, tests, CI | 18, 19 | 1.5 |
| Documentation and submission | 21 | 1.5 |
| P1 and P2 items | 2, 5, 10, 16, 17, 20, 3, 12 | remaining time, in that order |
