# security-portfolio-index

Generate a categorised Markdown index of a GitHub account's public repositories. Standard
library only, no credentials required, and byte-identical output for identical input — so the
index can be verified in CI instead of drifting.

Most portfolio pages are maintained by hand and go stale the day after they are written.
This one is generated from GitHub metadata, grouped by explicit keyword rules, and can be
checked in a pull request.

```
source          : file tests/fixtures/repos.json (unauthenticated)
repositories    : 7 of 8 after filtering
archived        : 1
with a licence  : 6
written         : docs/EXAMPLE.md
```

## What it produces

A Markdown file grouped by category, with a stable table per group:

```markdown
## DFIR and forensics (1)

| Repository | What it does | Language | Licence | Last push |
| --- | --- | --- | --- | --- |
| [dfir-mft-timeline-builder](https://github.com/…) | Build a ranked filesystem timeline from $MFT and USN journal exports… | Python | MIT | 2026-12-15 |
```

See [`docs/EXAMPLE.md`](docs/EXAMPLE.md) for the full file, generated from the bundled
fixture so it can be rebuilt offline.

## Usage

```bash
# real portfolio: public metadata needs no token
python -m portfolio build --user 11AyushPateL -o docs/PROJECTS.md

# optional token (raises the rate limit); read from the environment, never a flag
GITHUB_TOKEN=ghp_xxx python -m portfolio build --user 11AyushPateL

# offline, deterministic, used by CI and the tests
python -m portfolio build --user 11AyushPateL --from-file tests/fixtures/repos.json -o docs/EXAMPLE.md
python -m portfolio build --user 11AyushPateL --from-file tests/fixtures/repos.json -o docs/EXAMPLE.md --check
```

| Flag | Default | Notes |
| --- | --- | --- |
| `--user` | required | GitHub user or organisation |
| `--from-file` | none | Read a saved API response; skips the network entirely |
| `-o, --output` | `docs/PROJECTS.md` | Parent directories are created |
| `--check` | off | Write nothing; exit 1 if the file is out of date |
| `--include-forks` | off | Forks are excluded by default |
| `--exclude-archived` | off | Archived repositories are included by default |
| `--exclude NAME` | none | Repeatable |
| `--token-env` | `GITHUB_TOKEN` | Name of the environment variable holding the token |
| `--max-pages` | 10 | Pagination cap, 100 repositories per page |

Exit codes: `0` written or up to date, `1` `--check` found a stale index, `2` usage, network,
or input error.

## Classification

Repositories are grouped by explicit keyword scoring, not a model:

| Signal | Weight |
| --- | --- |
| Keyword in the repository name | 3 |
| Keyword in a topic | 3 |
| Keyword in the description or language | 1 |

The highest-scoring category wins; ties break alphabetically, so the output is
deterministic. `classify()` returns **all** matching categories, so a repository that spans
SOC and purple team is visible as such even though the table groups it once.

Categories: SOC and detection engineering, DFIR and forensics, GRC and compliance, Software
development, Purple team and threat hunting, Documentation and writeups, plus
`Uncategorised` for anything that matches nothing.

The keyword table lives in `portfolio/classify.py` and is meant to be edited: it encodes
vocabulary choices, not facts, and a portfolio for a different field needs a different table.

## Security notes

- **The token never travels in a URL.** It is sent as an `Authorization: Bearer` header, read
  from an environment variable chosen by `--token-env`. Passing secrets as CLI flags leaks them
  into shell history and process listings.
- **Requests are restricted to `https://api.github.com/`.** `build_request` refuses any other
  host, and the transport guard rejects non-HTTPS schemes and loopback or link-local hosts, so
  a redirect or a typo cannot turn the tool into an SSRF primitive against a local service.
- **User names are validated** against GitHub's own character set before being interpolated
  into the path, which prevents path traversal through `--user`.
- **No token is required or stored.** The default path is fully unauthenticated; the tool never
  writes credentials to disk.

## Tests

```bash
python -m pytest      # 44 tests
python -m ruff check .
```

Coverage includes payload parsing failures, licence normalisation, fork and archived
filtering, keyword weighting, deterministic rendering, Markdown cell escaping, pagination,
HTTP error mapping, the URL and host guards, and every CLI exit code. The network is never
touched: `fetch_repos` accepts an injected opener and the CLI accepts a fixture file.

## Limitations

- **Keyword classification is crude.** It cannot tell that `soc-notes` is a study repository
  rather than a detector, and it will mis-group names that borrow vocabulary from another
  field. Edit the table or move the repository by renaming it — there is no override file.
- **Pagination stops at `--max-pages`.** With 100 repositories per page the default covers 1000;
  beyond that the index is silently partial, so raise the cap if you need more.
- **Metadata only.** No README parsing, no commit history, no test-coverage badge, no
  attestations. What the table shows is what the API returns.
- **Dates are the last push, not a release.** A repository with a typo fix today looks as
  current as one with a real release.
- **GitHub Enterprise is unsupported.** `API_ROOT` is hard-coded to the public API.
- **`--check` compares bytes.** A trailing newline or a line-ending change is a failure, which
  is deliberate but will surprise anyone editing the generated file by hand.

## License

MIT — see [LICENSE](LICENSE).
