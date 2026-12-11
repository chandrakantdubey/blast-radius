"""CLI entry point. ``serve`` and ``import-advisories`` are implemented; the rest are stubs."""

import argparse
import asyncio
import dataclasses
import os
import sys
from pathlib import Path

from blast_radius.config import Settings
from blast_radius.db.repo import Repository
from blast_radius.db.worker import DbWorker
from blast_radius.errors import RepositoryError, StoreLocked
from blast_radius.ingest.pipeline import AdvisoryImportReport, import_advisories

COMMANDS = ("serve", "reset", "reseed", "import-advisories", "bench", "dump")

EXIT_USAGE = 2
EXIT_LOCKED = 3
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
        print(
            f"error: store '{_clean(path)}' is locked by another process.", file=sys.stderr
        )
        return EXIT_LOCKED
    except RepositoryError as exc:
        print(
            f"error: cannot open store '{_clean(path)}': {_clean(exc)}\n"
            f"Rebuild it with: {RESEED_COMMAND}",
            file=sys.stderr,
        )
        return EXIT_USAGE
    # uvicorn runs the lifespan, which closes the worker on shutdown.
    uvicorn.run(create_app(settings, worker=worker), host=args.host, port=args.port)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0
    if args.command == "import-advisories":
        return _cmd_import_advisories(args.store, args.dir)
    if args.command == "serve":
        return _cmd_serve(args)
    print(f"'{args.command}' is not implemented yet", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
