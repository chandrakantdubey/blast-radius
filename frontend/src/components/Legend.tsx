export function Legend() {
  return (
    <ul className="legend" aria-label="Graph legend">
      <li>
        <span className="lg lg-service" /> Service
      </li>
      <li>
        <span className="lg lg-pkg" /> Package version
      </li>
      <li>
        <span className="lg lg-pkg lg-affected" /> Affected version
      </li>
      <li>
        <span className="lg lg-adv" /> Advisory (colour = severity)
      </li>
      <li>
        <span className="lg-line lg-direct" /> Direct dependency
      </li>
      <li>
        <span className="lg-line lg-transitive" /> Transitive dependency
      </li>
      <li>
        <span className="lg-line lg-affects" /> Advisory affects
      </li>
    </ul>
  );
}
