import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Selection } from "../selection";
import { SeverityBadge } from "./SeverityBadge";
import { EcoBadge } from "./EcoBadge";

/** Landing view: real counts from the store and three starting points computed from the data. */
export function Overview({ onSelect }: { onSelect: (s: Selection) => void }) {
  const stats = useQuery({ queryKey: ["stats"], queryFn: api.stats });
  const services = useQuery({ queryKey: ["services"], queryFn: api.services });
  const shared = useQuery({ queryKey: ["shared", 2], queryFn: () => api.sharedExposure(2) });
  const plan = useQuery({ queryKey: ["fixplan", null], queryFn: () => api.fixPlan() });

  const topShared = shared.data?.entries[0];
  const widestStep = plan.data?.steps.reduce<(typeof plan.data.steps)[number] | undefined>(
    (best, s) => (!best || s.services.length > best.services.length ? s : best),
    undefined,
  );
  const mostExposed = services.data?.reduce<(typeof services.data)[number] | undefined>(
    (best, s) => (!best || s.exposure_count > best.exposure_count ? s : best),
    undefined,
  );
  const ecosystems = new Set(services.data?.map((s) => s.ecosystem));

  return (
    <div className="overview">
      <section className="hero">
        <h2>Trace a vulnerability through every service that installs it.</h2>
        <p>
          Lockfiles and OSV advisories live in one Relate graph. Each answer below is a Cypher traversal: which services
          reach an affected version, along which dependency path, and which upgrade removes the most paths.
        </p>
        {stats.data && services.data && (
          <dl className="kpis">
            <div>
              <dt>Services</dt>
              <dd>{services.data.length}</dd>
              <span>{[...ecosystems].join(" · ")}</span>
            </div>
            <div>
              <dt>Package versions</dt>
              <dd>{(stats.data.nodes.PackageVersion ?? 0).toLocaleString()}</dd>
              <span>installed, from real lockfiles</span>
            </div>
            <div>
              <dt>Advisories</dt>
              <dd>{(stats.data.nodes.Advisory ?? 0).toLocaleString()}</dd>
              <span>OSV records</span>
            </div>
            <div>
              <dt>Relationships</dt>
              <dd>{stats.data.total_relationships.toLocaleString()}</dd>
              <span>in one .rl file</span>
            </div>
          </dl>
        )}
      </section>

      <section className="starts" aria-label="Starting points">
        {topShared && (
          <button type="button" className="start" onClick={() => onSelect({ kind: "advisory", id: topShared.advisory_id })}>
            <span className="start-k">Most shared advisory</span>
            <span className="start-t">
              {topShared.advisory_id} <SeverityBadge severity={topShared.severity} />
            </span>
            <span className="start-d">{topShared.summary}</span>
            <span className="start-f">
              Reaches {topShared.service_count} services: {topShared.services.map((s) => s.service).join(", ")} →
            </span>
          </button>
        )}
        {widestStep && (
          <button
            type="button"
            className="start"
            onClick={() => onSelect({ kind: "fixstep", scope: null, rank: widestStep.rank })}
          >
            <span className="start-k">Upgrade with the widest reach</span>
            <span className="start-t">
              {widestStep.package} {widestStep.from_version} → {widestStep.to_version}
            </span>
            <span className="start-d">
              Clears {widestStep.advisories_cleared.length} advisories in {widestStep.services.length} services (fix step{" "}
              {widestStep.rank}).
            </span>
            <span className="start-f">See the paths it removes →</span>
          </button>
        )}
        {mostExposed && (
          <button type="button" className="start" onClick={() => onSelect({ kind: "service", name: mostExposed.name })}>
            <span className="start-k">Most exposed service</span>
            <span className="start-t">
              {mostExposed.name} <EcoBadge ecosystem={mostExposed.ecosystem} />
            </span>
            <span className="start-d">
              {mostExposed.exposure_count} exposures across {mostExposed.package_version_count} installed versions.
            </span>
            <span className="start-f">Open its exposures, most severe first →</span>
          </button>
        )}
        <button type="button" className="start" onClick={() => onSelect({ kind: "shared" })}>
          <span className="start-k">Systemic risk</span>
          <span className="start-t">Shared exposure</span>
          <span className="start-d">
            {shared.data ? `${shared.data.entries.length} advisories reach two or more services.` : "Advisories that reach several services."}
          </span>
          <span className="start-f">Open the ranking →</span>
        </button>
      </section>
    </div>
  );
}
