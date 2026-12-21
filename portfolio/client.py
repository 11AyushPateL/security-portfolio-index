"""Minimal GitHub REST client built on :mod:`urllib`.

Public repository metadata needs no credentials, so the default path has no token,
no dependency, and no configuration. A token is optional and is read from an
environment variable by the CLI — never from a command-line flag, which would leak it
into shell history and process listings.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any
from urllib import error, parse, request

from .model import PortfolioError, Repo, parse_repos

API_ROOT = "https://api.github.com"
USER_AGENT = "security-portfolio-index"
ACCEPT = "application/vnd.github+json"
API_VERSION = "2022-11-28"

_NEXT_LINK = re.compile(r'<([^>]+)>\s*;\s*rel="next"')


def build_request(url: str, *, token: str | None = None) -> request.Request:
    """Create the API request. The token goes in a header, never in the URL."""
    if not url.startswith(f"{API_ROOT}/"):
        raise PortfolioError(f"refusing to send a request to {url!r}: outside the GitHub API")

    headers = {
        "Accept": ACCEPT,
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": API_VERSION,
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return request.Request(url, headers=headers, method="GET")


def next_link(link_header: str | None) -> str | None:
    """Extract the ``rel="next"`` URL from a GitHub ``Link`` header, if present."""
    if not link_header:
        return None
    match = _NEXT_LINK.search(link_header)
    return match.group(1) if match else None


def _is_private_ip_host(host: str) -> bool:
    return host in {"localhost", "127.0.0.1", "::1"} or host.startswith("169.254.")


def _guard(url: str) -> None:
    parsed = parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname is None:
        raise PortfolioError(f"refusing non-HTTPS URL {url!r}")
    if _is_private_ip_host(parsed.hostname):
        raise PortfolioError(f"refusing request to internal host {parsed.hostname!r}")


def fetch_repos(
    user: str,
    *,
    token: str | None = None,
    timeout: float = 15.0,
    max_pages: int = 10,
    opener: Callable[..., Any] | None = None,
) -> list[Repo]:
    """Fetch a user's public repositories, following pagination up to ``max_pages``."""
    if not user or not re.fullmatch(r"[A-Za-z0-9-]{1,39}", user):
        raise PortfolioError(f"invalid GitHub user name {user!r}")

    open_url = opener or request.urlopen
    url = f"{API_ROOT}/users/{parse.quote(user)}/repos?per_page=100&sort=pushed"
    payload: list[Any] = []

    for _ in range(max_pages):
        _guard(url)
        try:
            with open_url(build_request(url, token=token), timeout=timeout) as response:
                body = response.read().decode("utf-8", errors="replace")
                link = response.headers.get("Link")
        except error.HTTPError as exc:
            if exc.code == 404:
                raise PortfolioError(f"GitHub user {user!r} was not found") from None
            if exc.code in {403, 429}:
                raise PortfolioError(
                    "GitHub rate limit reached; set a token in the environment "
                    "or wait for the hourly window to reset"
                ) from None
            raise PortfolioError(f"GitHub API returned HTTP {exc.code}") from None
        except error.URLError as exc:
            raise PortfolioError(f"cannot reach the GitHub API ({exc.reason})") from None

        try:
            chunk = json.loads(body)
        except json.JSONDecodeError as exc:
            raise PortfolioError(f"GitHub API returned invalid JSON ({exc})") from None

        if not isinstance(chunk, list):
            raise PortfolioError("GitHub API returned an unexpected payload shape")
        payload.extend(chunk)

        url = next_link(link)
        if not url:
            break

    return parse_repos(payload)


def load_fixture(path: str) -> list[Repo]:
    """Load repositories from a saved API response, for offline runs and tests."""
    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
    except OSError as exc:
        raise PortfolioError(f"cannot read {path}: {exc}") from None
    except json.JSONDecodeError as exc:
        raise PortfolioError(f"{path} is not valid JSON ({exc})") from None
    return parse_repos(payload)
