"""Repository metadata model and GitHub API payload parsing.

Only the fields the index actually renders are kept, and unknown payloads are rejected
rather than silently producing a half-empty table.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

REQUIRED_FIELDS = ("name", "html_url")


class PortfolioError(ValueError):
    """Raised when input cannot be turned into a repository list."""


@dataclass(frozen=True, slots=True)
class Repo:
    """The subset of GitHub repository metadata this tool uses."""

    name: str
    url: str
    description: str = ""
    language: str = ""
    stars: int = 0
    forks: int = 0
    topics: tuple[str, ...] = ()
    updated_at: str = ""
    archived: bool = False
    fork: bool = False
    license_name: str = ""
    default_branch: str = "main"

    @property
    def haystack(self) -> str:
        """Everything that can carry a topical keyword, lowercased and joined."""
        parts = [self.name, self.description, " ".join(self.topics), self.language]
        return " ".join(part for part in parts if part).lower()

    @property
    def short_description(self) -> str:
        text = " ".join(self.description.split())
        if not text:
            return "_No description provided._"
        return text if len(text) <= 200 else text[:197].rstrip() + "..."


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_topics(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(str(item).strip().lower() for item in value if str(item).strip())


def _as_license(value: Any) -> str:
    if isinstance(value, Mapping):
        name = value.get("spdx_id") or value.get("name") or ""
        return "" if name in {"NOASSERTION", "NONE"} else str(name)
    return ""


def parse_repo(payload: Mapping[str, Any]) -> Repo:
    """Convert one GitHub ``/users/{user}/repos`` object into a :class:`Repo`."""
    if not isinstance(payload, Mapping):
        raise PortfolioError("repository entry is not an object")

    missing = [key for key in REQUIRED_FIELDS if not str(payload.get(key, "")).strip()]
    if missing:
        raise PortfolioError(f"repository entry is missing {', '.join(missing)}")

    return Repo(
        name=str(payload["name"]),
        url=str(payload["html_url"]),
        description=str(payload.get("description") or "").strip(),
        language=str(payload.get("language") or "").strip(),
        stars=_as_int(payload.get("stargazers_count")),
        forks=_as_int(payload.get("forks_count")),
        topics=_as_topics(payload.get("topics")),
        updated_at=str(payload.get("pushed_at") or payload.get("updated_at") or ""),
        archived=bool(payload.get("archived", False)),
        fork=bool(payload.get("fork", False)),
        license_name=_as_license(payload.get("license")),
        default_branch=str(payload.get("default_branch") or "main"),
    )


def parse_repos(payload: Any) -> list[Repo]:
    """Convert a list of repository objects, reporting the first malformed one."""
    if not isinstance(payload, list):
        raise PortfolioError("expected a JSON array of repositories")

    repos: list[Repo] = []
    for index, entry in enumerate(payload):
        try:
            repos.append(parse_repo(entry))
        except PortfolioError as exc:
            raise PortfolioError(f"entry {index}: {exc}") from None
    return repos


@dataclass(frozen=True, slots=True)
class Filter:
    """Which repositories to include in the index."""

    include_forks: bool = False
    include_archived: bool = True
    exclude: tuple[str, ...] = field(default_factory=tuple)

    def keep(self, repo: Repo) -> bool:
        if repo.fork and not self.include_forks:
            return False
        if repo.archived and not self.include_archived:
            return False
        return not any(repo.name.lower() == name.lower() for name in self.exclude)

    def apply(self, repos: list[Repo]) -> list[Repo]:
        return [repo for repo in repos if self.keep(repo)]
