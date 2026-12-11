"""Parsers for TOML lockfiles: Cargo.lock (Requirement 2), uv.lock and poetry.lock (Requirement 3).

All three are pure functions from bytes to ``ParsedLockfile``; they never touch the store.
"""

import re
import tomllib
from typing import Any

from blast_radius.ingest.models import (
    DirectRef,
    ParsedEdge,
    ParsedLockfile,
    ParsedPackage,
    ParseError,
)
from blast_radius.ingest.pip_requirements import normalize_name

_TOML_LINE = re.compile(r"line (\d+)")


def _load(data: bytes, file_name: str) -> dict[str, Any]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ParseError(file_name, "line 1", f"not valid UTF-8: {exc.reason}") from None
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        m = _TOML_LINE.search(str(exc))
        raise ParseError(
            file_name, f"line {m.group(1) if m else 1}", f"not valid TOML: {exc}"
        ) from None


def _packages(doc: dict[str, Any], file_name: str) -> list[dict[str, Any]]:
    pkgs = doc.get("package", [])
    if not isinstance(pkgs, list):
        raise ParseError(file_name, "package", "expected an array of [[package]] tables")
    for i, p in enumerate(pkgs):
        if not isinstance(p, dict):
            raise ParseError(file_name, f"package[{i}]", "expected a table")
        for key in ("name", "version"):
            if not isinstance(p.get(key), str) or not p[key]:
                raise ParseError(file_name, f"package[{i}].{key}", "required string")
    return pkgs


def _result(
    fmt: str,
    eco: str,
    packages: set[tuple[str, str]],
    direct: set[DirectRef],
    edges: set[tuple[str, str, str, str]],
) -> ParsedLockfile:
    return ParsedLockfile(
        format=fmt,
        ecosystem=eco,
        packages=tuple(ParsedPackage(n, v) for n, v in sorted(packages)),
        direct=tuple(sorted(direct, key=lambda d: (d.name, d.version, d.dev))),
        edges=tuple(ParsedEdge(*e) for e in sorted(edges) if e[:2] != e[2:]),
    )


# --- Cargo.lock ---------------------------------------------------------------------------


def parse_cargo_lock(data: bytes, file_name: str = "Cargo.lock") -> ParsedLockfile:
    """One PackageVersion per [[package]] (crates.io), one DEPENDS_ON per dependency entry.

    Workspace members (entries without ``source``) are the Service's direct dependencies.
    Dependency strings are ``name``, ``name version`` or ``name version (source)``.
    """
    pkgs = _packages(_load(data, file_name), file_name)
    by_name: dict[str, list[str]] = {}
    for p in pkgs:
        by_name.setdefault(p["name"], []).append(p["version"])
    packages = {(p["name"], p["version"]) for p in pkgs}
    edges: set[tuple[str, str, str, str]] = set()
    for i, p in enumerate(pkgs):
        deps = p.get("dependencies", [])
        if not isinstance(deps, list):
            raise ParseError(
                file_name, f"package[{i}].dependencies", "expected an array of strings"
            )
        for j, dep in enumerate(deps):
            if not isinstance(dep, str) or not dep.strip():
                raise ParseError(file_name, f"package[{i}].dependencies[{j}]", "expected a string")
            parts = dep.split()
            name = parts[0]
            versions = by_name.get(name, [])
            if len(parts) >= 2:
                version = parts[1]
            elif len(versions) == 1:
                version = versions[0]
            else:
                raise ParseError(
                    file_name,
                    f"package[{i}].dependencies[{j}]",
                    f"cannot resolve {dep!r} to one locked version",
                )
            if (name, version) not in packages:
                raise ParseError(
                    file_name, f"package[{i}].dependencies[{j}]", f"{name} {version} is not locked"
                )
            edges.add((p["name"], p["version"], name, version))
    members = {DirectRef(p["name"], p["version"], False) for p in pkgs if "source" not in p}
    if not members:  # a lockfile of a library without a local member: every root is direct
        depended = {(e[2], e[3]) for e in edges}
        members = {DirectRef(n, v, False) for n, v in packages if (n, v) not in depended}
    return _result("cargo-lock", "crates.io", packages, members, edges)


# --- uv.lock ------------------------------------------------------------------------------


def _uv_refs(entries: Any, where: str, file_name: str) -> list[dict[str, Any]]:
    if entries is None:
        return []
    if not isinstance(entries, list) or not all(
        isinstance(e, dict) and "name" in e for e in entries
    ):
        raise ParseError(file_name, where, "expected an array of {name = ...} tables")
    return entries


def parse_uv_lock(data: bytes, file_name: str = "uv.lock") -> ParsedLockfile:
    """uv.lock: the project itself (source editable/virtual/directory) supplies the direct list."""
    pkgs = _packages(_load(data, file_name), file_name)
    roots = [
        p
        for p in pkgs
        if isinstance(p.get("source"), dict)
        and {"editable", "virtual", "directory"} & set(p["source"])
    ]
    locked = [p for p in pkgs if p not in roots]
    by_name: dict[str, list[str]] = {}
    for p in locked:
        by_name.setdefault(normalize_name(p["name"]), []).append(p["version"])

    def resolve(ref: dict[str, Any], where: str) -> tuple[str, str] | None:
        name = normalize_name(str(ref["name"]))
        versions = by_name.get(name, [])
        if isinstance(ref.get("version"), str):
            return (name, ref["version"]) if ref["version"] in versions else None
        if len(versions) == 1:
            return name, versions[0]
        if not versions:
            return None  # a reference to a workspace member or a missing package
        raise ParseError(
            file_name, where, f"{name} is locked at several versions; version required"
        )

    packages = {(normalize_name(p["name"]), p["version"]) for p in locked}
    edges: set[tuple[str, str, str, str]] = set()
    direct: set[DirectRef] = set()
    for i, p in enumerate(pkgs):
        src = (normalize_name(p["name"]), p["version"])
        groups: list[tuple[str, Any, bool]] = [("dependencies", p.get("dependencies"), False)]
        for key, dev in (("optional-dependencies", False), ("dev-dependencies", True)):
            table = p.get(key) or {}
            if not isinstance(table, dict):
                raise ParseError(file_name, f"package[{i}].{key}", "expected a table")
            groups += [(f"{key}.{g}", refs, dev) for g, refs in table.items()]
        for label, refs, dev in groups:
            for j, ref in enumerate(_uv_refs(refs, f"package[{i}].{label}", file_name)):
                target = resolve(ref, f"package[{i}].{label}[{j}]")
                if target is None:
                    continue
                if p in roots:
                    direct.add(DirectRef(target[0], target[1], dev))
                else:
                    edges.add((*src, *target))
    if not roots:
        depended = {(e[2], e[3]) for e in edges}
        direct = {DirectRef(n, v, False) for n, v in packages if (n, v) not in depended}
    # a package that is both a dev and a runtime direct dependency is runtime
    runtime = {(d.name, d.version) for d in direct if not d.dev}
    direct = {d for d in direct if not d.dev or (d.name, d.version) not in runtime}
    return _result("uv-lock", "PyPI", packages, direct, edges)


# --- poetry.lock --------------------------------------------------------------------------


def parse_poetry_lock(data: bytes, file_name: str = "poetry.lock") -> ParsedLockfile:
    """poetry.lock: edges from [package.dependencies]; direct = packages nothing else depends on.

    poetry.lock does not record which packages pyproject.toml asks for, so the roots of the
    dependency graph stand in for the direct list. Dependencies that are not locked (optional
    extras that were not selected) are skipped.
    """
    doc = _load(data, file_name)
    pkgs = _packages(doc, file_name)
    by_name: dict[str, list[str]] = {}
    for p in pkgs:
        by_name.setdefault(normalize_name(p["name"]), []).append(p["version"])
    packages = {(normalize_name(p["name"]), p["version"]) for p in pkgs}
    edges: set[tuple[str, str, str, str]] = set()
    for i, p in enumerate(pkgs):
        deps = p.get("dependencies") or {}
        if not isinstance(deps, dict):
            raise ParseError(file_name, f"package[{i}].dependencies", "expected a table")
        src = (normalize_name(p["name"]), p["version"])
        for dep in deps:
            for version in by_name.get(normalize_name(dep), []):
                edges.add((*src, normalize_name(dep), version))
    depended = {(e[2], e[3]) for e in edges if e[:2] != e[2:]}
    direct = {DirectRef(n, v, False) for n, v in packages if (n, v) not in depended}
    return _result("poetry-lock", "PyPI", packages, direct, edges)
