"""CLI entry point. ``serve`` and ``import-advisories`` are implemented; the rest are stubs."""

import argparse
import asyncio
import dataclasses
import os
import sys
from pathlib import Path

from blast_radius.config import Settings
from blast_radius.db.repo import Repository, StoreCounts
from blast_radius.db.worker import DbWorker
from blast_radius.errors import RepositoryError, StoreLocked
from blast_radius.ingest.pipeline import AdvisoryImportReport, import_advisories, reseed

COMMANDS = ("serve", "reset", "reseed", "import-advisories", "bench", "dump")

EXIT_USAGE = 2
EXIT_LOCKED = 3
DEFAULT_DATA_DIR = Path(__file__).resolve().parents[3] / "data"
RESEED_COMMAND = "uv run python -m blast_radius reseed"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="blast_radius", description="Blast Radius CLI")
    sub = parser.add_subparsers(dest="command")
    for name in COMMANDS:
        if name == "import-advisories":
            p = sub.add_parser(name, help="import OSV advisory JSON files into a store")
            p.add_argument("--store", required=True, help="path to the Relate store file")
            p.add_argument("--dir", default="data/osv", help="directory of OSV JSON files")
        elif name == "serve":
            p = sub.add_parser(name, help="run the REST API")
            p.add_argument("--store", default=None, help="path to the Relate store file")
            p.add_argument("--read-only", action="store_true", help="open the store read-only")
            p.add_argument("--host", default="127.0.0.1", help="bind address")
            p.add_argument("--port", type=int, default=8000, help="bind port")
        elif name in ("reset", "reseed"):
            p = sub.add_parser(
                name, help="rebuild the store" if name == "reseed" else "empty the store"
            )
            p.add_argument("--store", required=True, help="path to the Relate store file")
            if name == "reseed":
                p.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR), help="data directory")
        else:
            sub.add_parser(name, help=f"{name} (not implemented yet)")
    return parser


def _clean(value: object) -> str:
    """Strip control characters so untrusted file content cannot forge report lines."""
    return "".join(ch if ch.isprintable() else "?" for ch in str(value))


def format_report(report: AdvisoryImportReport) -> str:
    lines = [
        f"imported: {len(report.imported)}",
        f"skipped: {len(report.skipped)}",
        f"unmatched: {len(report.unmatched)}",
        f"affected versions linked: {report.affected_versions}",
        f"git ranges ignored: {report.git_ranges_ignored}",
    ]
    for item in report.skipped:
        lines.append(
            f"  skipped {_clean(item['file'])} field={_clean(item['field'])}: "
            f"{_clean(item['reason'])}"
        )
    for item in report.unmatched:
        lines.append(
            f"  unmatched {_clean(item['advisory'])} {_clean(item['package'])}"
            f"@{_clean(item['version'])}: {_clean(item['reason'])}"
        )
    return "\n".join(lines)


async def _import_advisories(store: str, directory: Path) -> AdvisoryImportReport:
    repo = await Repository.open(store)
    try:
        await repo.ensure_schema()
        return await import_advisories(repo, directory)
    finally:
        await repo.close()


def _cmd_import_advisories(store: str, directory: str) -> int:
    path = Path(directory)
    if not path.is_dir():
        print(f"advisory directory not found: {directory}", file=sys.stderr)
        return EXIT_USAGE
    report = asyncio.run(_import_advisories(store, path))
    print(format_report(report))
    return 0


def _delete_store(store: str) -> None:
    path = Path(store)
    if path.is_dir():
        raise IsADirectoryError(f"store path is a directory: {store}")
    path.unlink(missing_ok=True)


async def _reset(store: str, data_dir: Path | None) -> tuple[StoreCounts, int]:
    _delete_store(store)
    repo = await Repository.open(store)
    try:
        await repo.ensure_schema()
        skipped = 0
        if data_dir is not None:
            skipped = len((await reseed(repo, data_dir)).advisories.skipped)
        return await repo.counts(), skipped
    finally:
        await repo.close()


def _format_counts(counts: StoreCounts) -> str:
    nodes = ", ".join(f"{k}={v}" for k, v in sorted(counts.nodes.items()))
    rels = ", ".join(f"{k}={v}" for k, v in sorted(counts.relationships.items()))
    return (
        f"nodes: {counts.total_nodes} ({nodes})\n"
        f"relationships: {counts.total_relationships} ({rels})"
    )


def _cmd_reset(args: argparse.Namespace) -> int:
    try:
        counts, _ = asyncio.run(_reset(args.store, None))
    except (OSError, RepositoryError) as exc:
        print(f"error: cannot reset store '{_clean(args.store)}': {_clean(exc)}", file=sys.stderr)
        return EXIT_USAGE
    print(_format_counts(counts))
    return 0


def _cmd_reseed(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    if not (data_dir / "seeds" / "manifest.json").is_file():
        print(f"error: seed manifest not found under '{_clean(data_dir)}'", file=sys.stderr)
        return EXIT_USAGE
    try:
        counts, skipped = asyncio.run(_reset(args.store, data_dir))
    except (OSError, RepositoryError) as exc:
        print(f"error: cannot reseed store '{_clean(args.store)}': {_clean(exc)}", file=sys.stderr)
        return EXIT_USAGE
    print(_format_counts(counts))
    if skipped:
        print(f"skipped advisory files: {skipped}")
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from blast_radius.app import create_app

    settings = Settings.from_env()
    if args.store:
        settings = dataclasses.replace(settings, store_path=args.store)
    if args.read_only:
        settings = dataclasses.replace(settings, read_only=True)
    path = settings.store_path
    if not (os.path.isfile(path) and os.access(path, os.R_OK)):
        print(
            f"error: store file '{_clean(path)}' is missing or unreadable.\n"
            f"Rebuild it with: {RESEED_COMMAND}",
            file=sys.stderr,
        )
        return EXIT_USAGE
    try:
        worker = DbWorker(path, read_only=settings.read_only).start()
    except StoreLocked:
        print(f"error: store '{_clean(path)}' is locked by another process.", file=sys.stderr)
        return EXIT_LOCKED
    except RepositoryError as exc:
        print(
            f"error: cannot open store '{_clean(path)}': {_clean(exc)}\n"
            f"Rebuild it with: {RESEED_COMMAND}",
            file=sys.stderr,
        )
        return EXIT_USAGE
    # uvicorn runs the lifespan, which closes the worker on shutdown.
    from blast_radius.logging_setup import configure_logging

    configure_logging(settings.log_level)
    uvicorn.run(
        create_app(settings, worker=worker), host=args.host, port=args.port, log_config=None
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0
    if args.command == "import-advisories":
        return _cmd_import_advisories(args.store, args.dir)
    if args.command == "reset":
        return _cmd_reset(args)
    if args.command == "reseed":
        return _cmd_reseed(args)
    if args.command == "serve":
        return _cmd_serve(args)
    print(f"'{args.command}' is not implemented yet", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
