"""Render the portfolio index as deterministic Markdown.

The output depends only on the repository list, never on the clock, so the same input
produces the same bytes and ``--check`` can gate a pull request.
"""

from __future__ import annotations

from collections.abc import Iterable

from .classify import CATEGORIES, UNCATEGORISED, group
from .model import Repo

HEADER = """# Project Index

Every repository below is public, tested, and documented. The index is generated from
GitHub metadata by `portfolio build`; regenerate it instead of editing by hand.
"""


def _cell(value: str) -> str:
    return " ".join(value.split()).replace("|", "\\|") or "-"


def _date(value: str) -> str:
    return value[:10] if len(value) >= 10 else "-"


def _row(repo: Repo) -> str:
    name = f"[{_cell(repo.name)}]({repo.url})"
    return (
        f"| {name} | {_cell(repo.short_description)} | {_cell(repo.language)} "
        f"| {_cell(repo.license_name)} | {_date(repo.updated_at)} |"
    )


TABLE_HEADER = "| Repository | What it does | Language | Licence | Last push |"
TABLE_DIVIDER = "| --- | --- | --- | --- | --- |"


def build_index(repos: Iterable[Repo], *, user: str) -> str:
    """Render the full index for ``user``'s repositories."""
    items = sorted(repos, key=lambda repo: repo.name.lower())
    grouped = group(items)

    lines = [HEADER.rstrip("\n"), ""]
    lines.append(f"**Account:** [@{user}](https://github.com/{user})  ")
    lines.append(f"**Repositories:** {len(items)}  ")
    lines.append(f"**Archived:** {sum(1 for repo in items if repo.archived)}")
    lines.append("")

    if not items:
        lines.append("_No repositories matched the filter._")
        lines.append("")
        return "\n".join(lines)

    for category in list(CATEGORIES) + [UNCATEGORISED]:
        entries = grouped[category]
        if not entries:
            continue
        lines.append(f"## {category} ({len(entries)})")
        lines.append("")
        lines.append(TABLE_HEADER)
        lines.append(TABLE_DIVIDER)
        lines.extend(_row(repo) for repo in entries)
        lines.append("")

    languages = sorted({repo.language for repo in items if repo.language})
    licences = sorted({repo.license_name for repo in items if repo.license_name})
    lines.append("## Summary")
    lines.append("")
    lines.append(f"**Languages:** {', '.join(languages) if languages else 'none declared'}  ")
    lines.append(f"**Licences:** {', '.join(licences) if licences else 'none declared'}")
    lines.append("")
    return "\n".join(lines)
