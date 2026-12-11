"""CLI entry point. Subcommands are stubs until their tasks land."""

import argparse
import sys

COMMANDS = ("serve", "reset", "reseed", "import-advisories", "bench", "dump")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="blast_radius", description="Blast Radius CLI")
    sub = parser.add_subparsers(dest="command")
    for name in COMMANDS:
        sub.add_parser(name, help=f"{name} (not implemented yet)")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0
    print(f"'{args.command}' is not implemented yet", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
