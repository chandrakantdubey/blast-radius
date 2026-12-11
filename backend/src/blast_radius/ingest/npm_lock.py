"""Parser for npm `package-lock.json` (lockfileVersion 2 and 3). Pure: bytes in, model out."""

import json
from typing import Any

from blast_radius.ingest.models import (
    DirectRef,
    ParsedEdge,
    ParsedLockfile,
    ParsedPackage,
    ParseError,
)

DEFAULT_FILE_NAME = "package-lock.json"
MAX_NESTING = 64
_NM = "node_modules/"
_DEP_FIELDS = ("dependencies", "optionalDependencies", "peerDependencies")
_ROOT_FIELDS = ("dependencies", "devDependencies", "optionalDependencies")


def _package_name(key: str, entry: dict[str, Any]) -> str:
    name = entry.get("name")
    if isinstance(name, str) and name:
        return name
    idx = key.rfind(_NM)
    return key[idx + len(_NM) :] if idx >= 0 else key


def _resolve(packages: dict[str, Any], key: str, dep: str) -> str | None:
    """Node resolution: nearest enclosing node_modules first, then up to the root."""
    base = key
    while True:
        candidate = f"{base}/{_NM}{dep}" if base else f"{_NM}{dep}"
        entry = packages.get(candidate)
        if isinstance(entry, dict) and isinstance(entry.get("version"), str):
            return candidate
        if not base:
            return None
        idx = base.rfind("/" + _NM)
        base = base[:idx] if idx >= 0 else ""


def parse_package_lock(data: bytes, file_name: str = DEFAULT_FILE_NAME) -> ParsedLockfile:
    def fail(location: str, reason: str) -> ParseError:
        return ParseError(file_name, location, reason)

    try:
        doc = json.loads(data)
    except (ValueError, RecursionError) as exc:
        raise fail("$", f"not valid JSON: {exc}") from None
    if not isinstance(doc, dict):
        raise fail("$", "top level must be a JSON object")
    if doc.get("lockfileVersion") not in (2, 3) or isinstance(doc.get("lockfileVersion"), bool):
        raise fail("lockfileVersion", "unsupported lockfileVersion, expected 2 or 3")
    packages = doc.get("packages")
    if not isinstance(packages, dict):
        raise fail("packages", "missing or not an object")

    ids: dict[str, tuple[str, str]] = {}  # key -> (name, version)
    for key, entry in packages.items():
        if key == "":
            if not isinstance(entry, dict):
                raise fail("packages.", "root entry must be an object")
            continue
        if not isinstance(entry, dict):
            raise fail(f"packages.{key}", "entry must be an object")
        if key.count(_NM) > MAX_NESTING:
            raise fail(f"packages.{key}", f"node_modules nesting deeper than {MAX_NESTING}")
        if entry.get("link") is True or "version" not in entry:
            continue
        version = entry["version"]
        if not isinstance(version, str) or not version:
            raise fail(f"packages.{key}.version", "version must be a non-empty string")
        ids[key] = (_package_name(key, entry), version)

    edges: set[tuple[str, str, str, str]] = set()
    for key in ids:
        entry = packages[key]
        for field in _DEP_FIELDS:
            deps = entry.get(field)
            if deps is None:
                continue
            if not isinstance(deps, dict):
                raise fail(f"packages.{key}.{field}", "must be an object")
            for dep in deps:
                target = _resolve(packages, key, dep)
                if target is None or target not in ids:
                    continue
                if ids[target] == ids[key]:
                    continue
                edges.add((*ids[key], *ids[target]))

    direct: dict[str, DirectRef] = {}
    root = packages.get("")
    if isinstance(root, dict):
        for field in _ROOT_FIELDS:
            deps = root.get(field)
            if deps is None:
                continue
            if not isinstance(deps, dict):
                raise fail(f"packages..{field}", "must be an object")
            for dep in deps:
                target = _resolve(packages, "", dep)
                if target is None or target not in ids:
                    continue
                name, version = ids[target]
                prev = direct.get(dep)
                dev = field == "devDependencies" and (prev is None or prev.dev)
                direct[dep] = DirectRef(name, version, dev)

    return ParsedLockfile(
        format="npm-lock",
        ecosystem="npm",
        packages=tuple(ParsedPackage(n, v) for n, v in sorted(set(ids.values()))),
        direct=tuple(sorted(set(direct.values()), key=lambda d: (d.name, d.version, d.dev))),
        edges=tuple(ParsedEdge(*e) for e in sorted(edges)),
    )
