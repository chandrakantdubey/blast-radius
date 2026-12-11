"""CLI entry point. Only ``import-advisories`` is implemented; the rest are stubs."""

import argparse
import asyncio
import sys
from pathlib import Path

from blast_radius.db.repo import Repository
from blast_radius.ingest.pipeline import AdvisoryImportReport, import_advisories

COMMANDS = ("serve", "reset", "reseed", "import-advisories", "bench", "dump")

EXIT_USAGE = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="blast_radius", description="Blast Radius CLI")
    sub = parser.add_subparsers(dest="command")
    for name in COMMANDS:
        if name == "import-advisories":
            p = sub.add_parser(name, help="import OSV advisory JSON files into a store")
            p.add_argument("--store", required=True, help="path to the Relate store file")
            p.add_argument("--dir", default="data/osv", help="directory of OSV JSON files")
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


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0
    if args.command == "import-advisories":
        return _cmd_import_advisories(args.store, args.dir)
    print(f"'{args.command}' is not implemented yet", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
