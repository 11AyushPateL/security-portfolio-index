"""Tests for parsing, classification, rendering, the API client, and the CLI."""

from __future__ import annotations

import json
from pathlib import Path
from urllib import error

import pytest

from portfolio.classify import UNCATEGORISED, classify, group, primary_category, score
from portfolio.cli import main
from portfolio.client import _guard, build_request, fetch_repos, load_fixture, next_link
from portfolio.model import Filter, PortfolioError, Repo, parse_repo, parse_repos
from portfolio.render import build_index

FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "repos.json"
API = "https://api.github.com"


def repo(
    name: str, description: str = "", topics: tuple[str, ...] = (), language: str = ""
) -> Repo:
    return Repo(
        name=name,
        url=f"https://github.com/example/{name}",
        description=description,
        topics=topics,
        language=language,
    )


# -------------------------------------------------------------------- parsing


def test_parse_repo_keeps_rendered_fields():
    parsed = parse_repo(
        {
            "name": "demo",
            "html_url": "https://github.com/example/demo",
            "description": "  spaced   description ",
            "language": "Python",
            "stargazers_count": 3,
            "topics": ["SOC", "Detection"],
            "pushed_at": "2026-12-14T09:13:49Z",
            "license": {"spdx_id": "MIT"},
        }
    )
    assert parsed.name == "demo"
    assert parsed.stars == 3
    assert parsed.topics == ("soc", "detection")
    assert parsed.license_name == "MIT"
    assert parsed.description == "spaced   description"


def test_parse_repo_requires_name_and_url():
    with pytest.raises(PortfolioError, match="missing html_url"):
        parse_repo({"name": "demo"})
    with pytest.raises(PortfolioError, match="missing name"):
        parse_repo({"html_url": "https://github.com/example/demo"})


def test_parse_repo_normalises_license_noassertion():
    parsed = parse_repo(
        {
            "name": "demo",
            "html_url": "https://github.com/example/demo",
            "license": {"spdx_id": "NOASSERTION"},
        }
    )
    assert parsed.license_name == ""


def test_parse_repos_rejects_non_list():
    with pytest.raises(PortfolioError, match="JSON array"):
        parse_repos({"name": "demo"})


def test_parse_repos_reports_bad_entry_index():
    with pytest.raises(PortfolioError, match="entry 1"):
        parse_repos(
            [
                {"name": "ok", "html_url": "https://github.com/example/ok"},
                {"name": "bad"},
            ]
        )


def test_short_description_falls_back_and_truncates():
    assert repo("x").short_description == "_No description provided._"
    long_text = "a" * 400
    assert repo("x", long_text).short_description.endswith("...")
    assert len(repo("x", long_text).short_description) <= 200


# --------------------------------------------------------------------- filter


def test_filter_hides_forks_by_default():
    fork = Repo(name="f", url="u", fork=True)
    assert Filter().apply([fork]) == []
    assert Filter(include_forks=True).apply([fork]) == [fork]


def test_filter_can_drop_archived():
    archived = Repo(name="a", url="u", archived=True)
    assert Filter().apply([archived]) == [archived]
    assert Filter(include_archived=False).apply([archived]) == []


def test_filter_excludes_named_repositories_case_insensitively():
    kept = repo("keep")
    dropped = repo("Drop-Me")
    assert Filter(exclude=("drop-me",)).apply([kept, dropped]) == [kept]


# --------------------------------------------------------------- classification


@pytest.mark.parametrize(
    ("candidate", "expected"),
    [
        (repo("soc-logon-detector", topics=("detection",)), "SOC and detection engineering"),
        (repo("dfir-mft-timeline", topics=("forensics",)), "DFIR and forensics"),
        (repo("grc-control-evidence", topics=("compliance",)), "GRC and compliance"),
        (repo("asset-inventory-api", topics=("fastapi",)), "Software development"),
        (repo("purple-sigma-rules", topics=("purple-team",)), "Purple team and threat hunting"),
        (repo("writeup-collection", topics=("docs",)), "Documentation and writeups"),
    ],
)
def test_primary_category_matches_expected(candidate: Repo, expected: str):
    assert primary_category(candidate) == expected


def test_uncategorised_when_nothing_matches():
    assert primary_category(repo("zzz-quux", "nothing topical")) == UNCATEGORISED
    assert classify(repo("zzz-quux", "nothing topical")) == (UNCATEGORISED,)


def test_name_and_topics_outweigh_description():
    candidate = repo(
        "dfir-mft-parser",
        "generic api service tool for compliance audit evidence",
        topics=("forensics",),
    )
    assert primary_category(candidate) == "DFIR and forensics"
    scores = {item.category: item.points for item in score(candidate)}
    assert scores["DFIR and forensics"] > scores["Software development"]


def test_scores_are_sorted_descending():
    points = [item.points for item in score(repo("soc-detection-siem-api", topics=("log",)))]
    assert points == sorted(points, reverse=True)


def test_group_uses_declared_order_and_sorts_names():
    repos = [
        repo("b-api", topics=("fastapi",)),
        repo("a-mft", topics=("dfir",)),
        repo("c-api", topics=("fastapi",)),
    ]
    grouped = group(repos)
    assert [item.name for item in grouped["Software development"]] == ["b-api", "c-api"]
    assert list(grouped)[0] == "SOC and detection engineering"


# -------------------------------------------------------------------- rendering


def test_index_is_deterministic():
    repos = [repo("b-api", topics=("fastapi",)), repo("a-mft", topics=("dfir",))]
    first = build_index(repos, user="example")
    second = build_index(list(reversed(repos)), user="example")
    assert first == second


def test_index_contains_links_and_headings():
    document = build_index([repo("a-mft", topics=("dfir",))], user="example")
    assert "## DFIR and forensics (1)" in document
    assert "[a-mft](https://github.com/example/a-mft)" in document
    assert "**Account:** [@example](https://github.com/example)" in document


def test_index_handles_empty_input():
    document = build_index([], user="example")
    assert "_No repositories matched the filter._" in document


def test_index_escapes_pipes_in_descriptions():
    document = build_index([repo("a", "alpha | beta")], user="example")
    assert "alpha \\| beta" in document


def test_index_reports_licence_and_language_summary():
    licensed = Repo(name="a", url="u", language="Python", license_name="MIT")
    document = build_index([licensed], user="example")
    assert "**Languages:** Python" in document
    assert "**Licences:** MIT" in document


# ----------------------------------------------------------------- API client


def test_build_request_refuses_non_github_urls():
    with pytest.raises(PortfolioError, match="outside the GitHub API"):
        build_request("https://evil.example/api.github.com/users/x/repos")


def test_build_request_puts_token_in_header_not_url():
    token = "ghp_example_token_value"
    prepared = build_request(f"{API}/users/example/repos", token=token)
    assert prepared.get_header("Authorization") == f"Bearer {token}"
    assert token not in prepared.full_url


def test_build_request_without_token_has_no_authorization_header():
    prepared = build_request(f"{API}/users/example/repos")
    assert prepared.get_header("Authorization") is None


def test_next_link_extracts_and_returns_none():
    header = f'<{API}/users/x/repos?page=2>; rel="next", <{API}/users/x/repos?page=5>; rel="last"'
    assert next_link(header) == f"{API}/users/x/repos?page=2"
    assert next_link(None) is None
    assert next_link('<x>; rel="last"') is None


@pytest.mark.parametrize(
    "url",
    ["http://api.github.com/users/x/repos", "https://127.0.0.1/users/x", "file:///etc/passwd"],
)
def test_guard_rejects_unsafe_urls(url: str):
    with pytest.raises(PortfolioError):
        _guard(url)


class FakeResponse:
    def __init__(self, payload, headers: dict | None = None):
        self._body = json.dumps(payload).encode("utf-8")
        self.headers = headers or {}

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *exc) -> bool:
        return False


def test_fetch_repos_reads_one_page():
    seen: list[str] = []

    def opener(prepared, timeout=None):
        seen.append(prepared.full_url)
        return FakeResponse([{"name": "demo", "html_url": "https://github.com/x/demo"}])

    repos = fetch_repos("example", opener=opener)
    assert [item.name for item in repos] == ["demo"]
    assert seen[0].startswith(f"{API}/users/example/repos")


def test_fetch_repos_follows_pagination_and_stops():
    pages = [
        FakeResponse(
            [{"name": "one", "html_url": "https://github.com/x/one"}],
            {"Link": f'<{API}/users/x/repos?page=2>; rel="next"'},
        ),
        FakeResponse([{"name": "two", "html_url": "https://github.com/x/two"}]),
    ]
    calls: list[str] = []

    def opener(prepared, timeout=None):
        calls.append(prepared.full_url)
        return pages.pop(0)

    repos = fetch_repos("x", opener=opener)
    assert [item.name for item in repos] == ["one", "two"]
    assert len(calls) == 2


def test_fetch_repos_maps_404_to_a_clear_error():
    def opener(prepared, timeout=None):
        raise error.HTTPError(prepared.full_url, 404, "Not Found", {}, None)

    with pytest.raises(PortfolioError, match="was not found"):
        fetch_repos("nobody", opener=opener)


def test_fetch_repos_maps_rate_limit():
    def opener(prepared, timeout=None):
        raise error.HTTPError(prepared.full_url, 403, "Forbidden", {}, None)

    with pytest.raises(PortfolioError, match="rate limit"):
        fetch_repos("example", opener=opener)


def test_fetch_repos_rejects_invalid_user_name():
    with pytest.raises(PortfolioError, match="invalid GitHub user name"):
        fetch_repos("../etc/passwd", opener=lambda *a, **k: None)


def test_load_fixture_reads_the_pack():
    repos = load_fixture(str(FIXTURE))
    assert len(repos) == 8


def test_load_fixture_reports_bad_json(tmp_path: Path):
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    with pytest.raises(PortfolioError, match="not valid JSON"):
        load_fixture(str(broken))


# ------------------------------------------------------------------------- CLI


def test_cli_build_from_fixture(tmp_path: Path):
    output = tmp_path / "docs" / "PROJECTS.md"
    assert main(["build", "--user", "example", "--from-file", str(FIXTURE), "-o", str(output)]) == 0
    text = output.read_text(encoding="utf-8")
    assert "dfir-mft-timeline-builder" in text
    assert "forked-awesome-lists" not in text  # forks excluded by default


def test_cli_include_forks_and_exclude_archived(tmp_path: Path):
    output = tmp_path / "PROJECTS.md"
    main(
        [
            "build",
            "--user",
            "example",
            "--from-file",
            str(FIXTURE),
            "-o",
            str(output),
            "--include-forks",
            "--exclude-archived",
        ]
    )
    text = output.read_text(encoding="utf-8")
    assert "forked-awesome-lists" in text
    assert "old-certificate-notes" not in text


def test_cli_check_passes_after_build(tmp_path: Path):
    output = tmp_path / "PROJECTS.md"
    args = ["build", "--user", "example", "--from-file", str(FIXTURE), "-o", str(output)]
    assert main(args) == 0
    assert main(args + ["--check"]) == 0


def test_cli_check_detects_stale_output(tmp_path: Path):
    output = tmp_path / "PROJECTS.md"
    args = ["build", "--user", "example", "--from-file", str(FIXTURE), "-o", str(output)]
    main(args)
    output.write_text("stale\n", encoding="utf-8")
    assert main(args + ["--check"]) == 1


def test_cli_check_without_existing_file_fails(tmp_path: Path):
    output = tmp_path / "PROJECTS.md"
    assert (
        main(
            [
                "build",
                "--user",
                "example",
                "--from-file",
                str(FIXTURE),
                "-o",
                str(output),
                "--check",
            ]
        )
        == 1
    )


def test_cli_missing_fixture_returns_two(tmp_path: Path):
    assert (
        main(
            [
                "build",
                "--user",
                "example",
                "--from-file",
                str(tmp_path / "nope.json"),
                "-o",
                str(tmp_path / "out.md"),
            ]
        )
        == 2
    )
