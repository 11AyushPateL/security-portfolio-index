"""Classify repositories into portfolio categories using explicit keyword weights.

The scoring is transparent on purpose: a reader can look at the table below and know
exactly why a repository landed in a category, which is not true of a model-based
classifier and matters when the output is a public portfolio page.
"""

from __future__ import annotations

from dataclasses import dataclass

from .model import Repo

UNCATEGORISED = "Uncategorised"

#: category -> keywords. Matching is substring-based on the lowercased haystack, so
#: ``log`` also matches ``logon``. That is intended for detection-engineering vocabulary.
CATEGORIES: dict[str, tuple[str, ...]] = {
    "SOC and detection engineering": (
        "soc",
        "detection",
        "siem",
        "sigma",
        "logon",
        "alert",
        "triage",
        "wazuh",
        "splunk",
        "edr",
        "log",
        "hunt",
    ),
    "DFIR and forensics": (
        "dfir",
        "forensic",
        "mft",
        "timeline",
        "artifact",
        "memory",
        "evtx",
        "incident",
        "triage kit",
    ),
    "GRC and compliance": (
        "grc",
        "compliance",
        "iso 27001",
        "iso27001",
        "nist",
        "control",
        "evidence",
        "audit",
        "risk",
        "policy",
        "playbook",
    ),
    "Software development": (
        "api",
        "fastapi",
        "service",
        "app",
        "cli",
        "library",
        "toolkit",
        "docker",
        "database",
        "sqlite",
    ),
    "Purple team and threat hunting": (
        "purple",
        "mitre",
        "attack",
        "adversary",
        "emulation",
        "atomic",
        "threat",
        "simulation",
    ),
    "Documentation and writeups": (
        "docs",
        "writeup",
        "notes",
        "guide",
        "handbook",
        "portfolio",
        "index",
    ),
}

#: A hit in the repository name or a topic is worth more than one in the description,
#: because those are deliberate signals rather than incidental prose.
NAME_WEIGHT = 3
TOPIC_WEIGHT = 3
TEXT_WEIGHT = 1


@dataclass(frozen=True, slots=True)
class Score:
    category: str
    points: int


def score(repo: Repo) -> list[Score]:
    """Return every category with a non-zero score, highest first."""
    name = repo.name.lower()
    description = repo.description.lower()
    topics = " ".join(repo.topics)
    language = repo.language.lower()

    scored: list[Score] = []
    for category, keywords in CATEGORIES.items():
        points = 0
        for keyword in keywords:
            if keyword in name:
                points += NAME_WEIGHT
            if keyword in topics:
                points += TOPIC_WEIGHT
            if keyword in description or keyword in language:
                points += TEXT_WEIGHT
        if points:
            scored.append(Score(category, points))

    scored.sort(key=lambda item: (-item.points, item.category))
    return scored


def classify(repo: Repo) -> tuple[str, ...]:
    """All categories a repository matches, best first."""
    return tuple(item.category for item in score(repo)) or (UNCATEGORISED,)


def primary_category(repo: Repo) -> str:
    """The single category used to group the repository in the index."""
    scored = score(repo)
    return scored[0].category if scored else UNCATEGORISED


def group(repos: list[Repo]) -> dict[str, list[Repo]]:
    """Group repositories by primary category, in the declared category order."""
    grouped: dict[str, list[Repo]] = {category: [] for category in CATEGORIES}
    grouped[UNCATEGORISED] = []

    for repo in repos:
        grouped[primary_category(repo)].append(repo)

    for items in grouped.values():
        items.sort(key=lambda repo: repo.name.lower())
    return grouped
