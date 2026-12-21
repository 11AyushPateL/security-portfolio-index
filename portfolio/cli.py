"""Command line interface for the portfolio index generator."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from .client import fetch_repos, load_fixture
from .model import Filter, PortfolioError, Repo
from .render import build_index

EPILOG = (
    "Exit codes: 0 = index written or up to date, 1 = --check found a stale index, "
    "2 = usage, network, or input error."
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="portfolio",
        description=(
            "Generate a categorised Markdown index of a GitHub account's public repositories. "
            "No credentials are required for public data."
        ),
        epilog=EPILOG,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="Generate the index.")
    build.add_argument("--user", required=True, help="GitHub user or organisation name.")
    build.add_argument(
        "--from-file",
        dest="from_file",
        default=None,
        help="Read a saved API response instead of calling GitHub (offline use, tests).",
    )
    build.add_argument(
        "-o",
        "--output",
        default="docs/PROJECTS.md",
        help="Output path (default: docs/PROJECTS.md).",
    )
    build.add_argument(
        "--check",
        action="store_true",
        help="Do not write; exit 1 if the existing file is out of date.",
    )
    build.add_argument("--include-forks", action="store_true", help="Include forked repositories.")
    build.add_argument(
        "--exclude-archived",
        action="store_true",
        help="Leave archived repositories out of the index.",
    )
    build.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="NAME",
        help="Repository name to exclude (repeatable).",
    )
    build.add_argument(
        "--token-env",
        default="GITHUB_TOKEN",
        help="Environment variable holding an optional API token (default: GITHUB_TOKEN).",
    )
    build.add_argument("--max-pages", type=int, default=10, help="Pagination limit (default: 10).")
    build.add_argument("--quiet", action="store_true", help="Suppress the console summary.")
    return parser


def _collect(args: argparse.Namespace) -> tuple[list[Repo], bool]:
    """Return repositories and whether a token was found (for the summary line)."""
    if args.from_file:
        return load_fixture(args.from_file), False

    token = os.environ.get(args.token_env) or None
    repos = fetch_repos(args.user, token=token, max_pages=args.max_pages)
    return repos, token is not None


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        repos, used_token = _collect(args)
    except PortfolioError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    selection = Filter(
        include_forks=args.include_forks,
        include_archived=not args.exclude_archived,
        exclude=tuple(args.exclude),
    )
    kept = selection.apply(repos)
    document = build_index(kept, user=args.user)
    output = Path(args.output)

    if args.check:
        if not output.exists():
            print(f"error: {output} does not exist; run without --check", file=sys.stderr)
            return 1
        if output.read_text(encoding="utf-8") != document:
            print(
                f"error: {output} is out of date; regenerate it with 'portfolio build'",
                file=sys.stderr,
            )
            return 1
        if not args.quiet:
            print(f"{output} is up to date ({len(kept)} repositories)")
        return 0

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(document, encoding="utf-8")

    if not args.quiet:
        source = f"file {args.from_file}" if args.from_file else "GitHub API"
        print(f"source          : {source}{'' if used_token else ' (unauthenticated)'}")
        print(f"repositories    : {len(kept)} of {len(repos)} after filtering")
        print(f"archived        : {sum(1 for repo in kept if repo.archived)}")
        print(f"with a licence  : {sum(1 for repo in kept if repo.license_name)}")
        print(f"written         : {output}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
