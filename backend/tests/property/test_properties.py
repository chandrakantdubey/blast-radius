# ruff: noqa: E501
"""Property-based tests for design Properties 2, 6, 16, 17, 18 and 23."""
import random
import re
from pathlib import Path

import semver as semver_oracle
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from blast_radius.app import create_app
from blast_radius.config import Settings
from blast_radius.fixplan import Atom, canonical_json, plan
from blast_radius.ingest.pip_requirements import normalize_name, parse_requirements
from blast_radius.versions import semver
from blast_radius.versions.ranges import Event, OsvRange, Verdict, evaluate

# --- Property 2: requirements.txt render-parse round trip ---------------------------------

_name = st.from_regex(r"[A-Za-z][A-Za-z0-9]{0,5}([._-][A-Za-z0-9]{1,4}){0,2}", fullmatch=True)
_ver = st.from_regex(r"[0-9]{1,2}\.[0-9]{1,2}(\.[0-9]{1,2})?", fullmatch=True)


# Feature: core-product, Property 2: requirements.txt render-parse round trip
@given(
    st.dictionaries(_name, _ver, min_size=1, max_size=8),
    st.lists(st.sampled_from(["", "# note", "   "]), max_size=4),
    st.randoms(use_true_random=False),
)
def test_requirements_round_trip(pins: dict[str, str], noise: list[str], rnd: random.Random) -> None:
    by_norm: dict[str, str] = {}
    for n, v in pins.items():
        by_norm.setdefault(normalize_name(n), v)
    lines = []
    for n, v in pins.items():
        if by_norm[normalize_name(n)] != v:
            continue
        style = rnd.randrange(4)
        line = f"{n}=={v}"
        if style == 1:
            line = f"{n}[extra]=={v} ; python_version >= '3.8'"
        elif style == 2:
            line = f"{n}=={v} \\\n    --hash=sha256:{'a' * 64}"
        elif style == 3:
            line = f"{n}=={v}  # pinned"
        lines.append(line)
    lines += noise
    rnd.shuffle(lines)
    parsed = parse_requirements("\n".join(lines).encode())
    got = {(p.name, p.version) for p in parsed.packages}
    want = {(normalize_name(n), v) for n, v in pins.items() if by_norm[normalize_name(n)] == v}
    assert got == want
    assert {(d.name, d.version) for d in parsed.direct} == want


# --- Property 6: SemVer ordering and evaluation agree with an oracle ----------------------

_pre = st.one_of(st.none(), st.from_regex(r"(alpha|beta|rc)(\.(0|[1-9][0-9]?))?|0|[1-9][0-9]?", fullmatch=True))
_semver = st.builds(
    lambda a, b, c, pre, build: f"{a}.{b}.{c}" + (f"-{pre}" if pre else "") + (f"+{build}" if build else ""),
    st.integers(0, 4),
    st.integers(0, 4),
    st.integers(0, 4),
    _pre,
    st.one_of(st.none(), st.from_regex(r"[0-9a-z]{1,4}", fullmatch=True)),
)


# Feature: core-product, Property 6: SemVer range evaluation agrees with an independent oracle
@given(_semver, _semver)
def test_semver_order_matches_oracle(a: str, b: str) -> None:
    assert semver.compare(a, b) == semver_oracle.Version.parse(a).compare(b)


@given(_semver, st.lists(_semver, min_size=1, max_size=4), st.sampled_from(["fixed", "last_affected"]))
def test_semver_single_range_matches_interval_definition(v: str, bounds: list[str], end: str) -> None:
    lo, hi = sorted(bounds[:2] if len(bounds) > 1 else [bounds[0], bounds[0]], key=semver_oracle.Version.parse)
    rng = OsvRange("SEMVER", (Event("introduced", lo), Event(end, hi)))  # type: ignore[arg-type]
    cmp_lo = semver_oracle.Version.parse(v).compare(lo)
    cmp_hi = semver_oracle.Version.parse(v).compare(hi)
    inside = cmp_lo >= 0 and (cmp_hi < 0 if end == "fixed" else cmp_hi <= 0)
    for eco in ("npm", "crates.io"):
        verdict, _ = evaluate(eco, v, (rng,), ())
        assert (verdict is Verdict.AFFECTED) == inside


@given(st.from_regex(r"[a-z]{1,4}|[0-9]{1,2}\.x|v?[0-9]\.[0-9]", fullmatch=True))
def test_invalid_semver_is_never_affected(v: str) -> None:
    rng = OsvRange("SEMVER", (Event("introduced", "0"),))
    verdict, _ = evaluate("npm", v, (rng,), ())
    assert verdict is not Verdict.AFFECTED


# --- Properties 16, 17, 18: fix plan accounting, correctness and determinism --------------


@st.composite
def _atoms(draw: st.DrawFn) -> list[Atom]:
    atoms = []
    for i in range(draw(st.integers(1, 12))):
        service = draw(st.sampled_from(["s1", "s2", "s3"]))
        pkg = draw(st.sampled_from(["p", "q", "r"]))
        installed = draw(st.integers(0, 5))
        fixed_at = draw(st.one_of(st.none(), st.integers(installed + 1, 8)))
        advisory = f"ADV-{pkg}-{fixed_at}-{i % 3}"
        fixed = (f"1.0.{fixed_at}",) if fixed_at is not None else ()
        events = (Event("introduced", "0"),) + ((Event("fixed", f"1.0.{fixed_at}"),) if fixed else ())
        atoms.append(
            Atom(
                service=service,
                advisory=advisory,
                eco="npm",
                name=pkg,
                version=f"1.0.{installed}",
                length=draw(st.integers(1, 4)),
                path=(("Service", service, None, "npm"), ("PackageVersion", pkg, f"1.0.{installed}", "npm")),
                fixed=fixed,
                ranges=(OsvRange("SEMVER", events),),
            )
        )
    return atoms


def _pairs(atoms: list[Atom]) -> set[tuple[str, str]]:
    return {(a.service, a.advisory) for a in atoms}


# Feature: core-product, Property 16: Plan accounting
@given(_atoms())
def test_plan_accounting(atoms: list[Atom]) -> None:
    p = plan(atoms)
    remaining = p["total_pairs"]
    assert p["total_pairs"] == len(_pairs(atoms))
    for step in p["steps"]:
        assert step["remaining_pairs"] == remaining - step["cleared_pairs"]
        assert step["remaining_pairs"] <= remaining
        remaining = step["remaining_pairs"]
    unfixable_pairs = {(u["service"], u["advisory_id"]) for u in p["unfixable"]}
    assert p["remaining_pairs"] == remaining == len(unfixable_pairs)
    no_fix = {(a.name, a.version) for a in atoms if not a.fixed}
    assert all((s["package"], s["from_version"]) not in no_fix or s["to_version"] for s in p["steps"])


# Feature: core-product, Property 17: Fix plan clears the advisories it claims
@given(_atoms())
def test_plan_clears_what_it_claims(atoms: list[Atom]) -> None:
    p = plan(atoms)
    by_adv = {a.advisory: a for a in atoms}
    cleared_pairs = 0
    for step in p["steps"]:
        for adv in step["advisories_cleared"]:
            verdict, _ = evaluate("npm", step["to_version"], by_adv[adv].ranges, ())
            assert verdict is Verdict.NOT_AFFECTED
        assert semver.compare(step["to_version"], step["from_version"]) > 0
        cleared_pairs += step["cleared_pairs"]
    unfixable_pairs = {(u["service"], u["advisory_id"]) for u in p["unfixable"]}
    assert cleared_pairs + len(unfixable_pairs) == len(_pairs(atoms))


# Feature: core-product, Property 18: Fix plan output is deterministic
@given(_atoms(), st.randoms(use_true_random=False))
def test_plan_is_deterministic(atoms: list[Atom], rnd: random.Random) -> None:
    shuffled = list(atoms)
    rnd.shuffle(shuffled)
    first = canonical_json(plan(atoms))
    assert canonical_json(plan(shuffled)) == first == canonical_json(plan(atoms))


# --- Property 23: service name validation -------------------------------------------------

_NAME = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_client: TestClient | None = None


def _app_client(tmp: Path) -> TestClient:
    global _client
    if _client is None:
        settings_ = Settings(store_path=str(tmp / "p23.rl"), static_dir=str(tmp / "no-ui"))
        _client = TestClient(create_app(settings_))
        _client.__enter__()
    return _client


# Feature: core-product, Property 23: Service name validation accepts exactly the specified pattern
@settings(max_examples=60, deadline=None)
@given(st.one_of(st.from_regex(r"[A-Za-z0-9._-]{1,70}", fullmatch=True), st.text(min_size=1, max_size=20)))
def test_service_name_validation(tmp_path_factory, name: str) -> None:
    client = _app_client(tmp_path_factory.mktemp("p23", numbered=False) if _client is None else Path("."))
    if name in (".", ".."):
        return  # dot segments are normalized away by URL handling before routing
    from urllib.parse import quote

    r = client.post(
        f"/api/services/{quote(name, safe='')}/lockfile?format=npm",
        content=b"{}",
        headers={"content-type": "application/octet-stream"},
    )
    accepted = r.status_code == 422 and r.json()["error"]["code"] == "invalid_lockfile"
    assert accepted == bool(_NAME.match(name)), (name, r.status_code, r.text[:200])
