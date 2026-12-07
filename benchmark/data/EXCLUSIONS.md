# Candidate exclusion log

`benchmark/data/exclusions.json` records candidates that were rejected before evaluation.
Reasons are based on cached GitHub API records, pull request patches, and base-commit
snapshots. No reviewer identity or human-review date is stored.

## Format

```json
{
  "schema_version": 2,
  "rejected_candidates": [
    {
      "id": "owner-repo-123",
      "repository": "owner/repo",
      "issue_number": 123,
      "reason": "The closing PR changed only generated files.",
      "evidence_checked_on": "2026-11-24"
    }
  ]
}
```

`reason` is required. `reviewer` and `reviewed_at` are forbidden, as are unknown keys.
`evidence_checked_on` uses `YYYY-MM-DD` and records when OpenCode inspected the evidence.
IDs must be unique. `repository` uses `owner/name` format. `issue_number` is a positive
integer.

## Selection rules for the 24 newer cases

These rules apply only to the 24 cases newly added after the pilot phase. They were not
applied retrospectively to the three retained `psf/requests` pilot cases
(`6711`/`7315`, `7432`/`7433`, and `7375`/`7376`). Those pilot cases were carried
forward from earlier evaluation work and are not claimed to be independent of earlier
development or mapper tuning.

For the 24 newer cases, include only candidates that satisfy all of the following:

- Public Python 3 repositories.
- Active within the last two years.
- Closed issues with exactly one merged PR that has a documented issue relationship
  (standard closing-style reference, or the one retained partial-fix exception).
- One to three relevant production Python files.
- No generated, vendored, incidental, or test-only ground truth.
- No repositories or issues previously used to tune or test the mapper.

Exclude any candidate that fails one of these rules and record the reason in
`exclusions.json`.

## Recorded rejections

| Candidate | Evidence | Reason |
|---|---|---|
| `pydantic/pydantic#14291` | [issue](https://github.com/pydantic/pydantic/issues/14291), [PR](https://github.com/pydantic/pydantic/pull/14293) | Closing PR changed only `pydantic-core` Rust sources and tests. |
| `pytest-dev/pytest#15201` | [issue](https://github.com/pytest-dev/pytest/issues/15201), [PR](https://github.com/pytest-dev/pytest/pull/15298) | Closing PR changed four production Python files, exceeding the schema limit. |
| `pytest-dev/pytest#15190` | [issue](https://github.com/pytest-dev/pytest/issues/15190), [PR](https://github.com/pytest-dev/pytest/pull/15192) | Linked PR changed only documentation configuration and tests. |
| `pytest-dev/pytest#7627` | [issue](https://github.com/pytest-dev/pytest/issues/7627), [PR](https://github.com/pytest-dev/pytest/pull/14963) | PR says `Refs #7623` and refactors documentation; no direct fix evidence for this issue. |
| `pallets/werkzeug#3272` | [issue](https://github.com/pallets/werkzeug/issues/3272), [PR](https://github.com/pallets/werkzeug/pull/3273) | Linked PR changed only documentation. |
| `pallets/werkzeug#3245` | [issue](https://github.com/pallets/werkzeug/issues/3245), [PR](https://github.com/pallets/werkzeug/pull/3246) | No PR body or timeline event linked the candidate PR to the issue. |
| `encode/httpx#2788` | [issue](https://github.com/encode/httpx/issues/2788), [PR](https://github.com/encode/httpx/pull/3045) | PR was only mentioned in an issue comment; it is not a merged closing PR. |
| `encode/httpx#2995` | [discussion](https://github.com/encode/httpx/discussions/2995), [PR](https://github.com/encode/httpx/pull/2998) | Candidate link is a discussion rather than a closed issue with a merged closing PR. |
| `encode/httpx#3381` | [issue](https://github.com/encode/httpx/issues/3381), [PR](https://github.com/encode/httpx/pull/3387) | PR says `Related issue #3381`; evidence does not establish a closing relationship. |

This file is compiled from fixed evidence in `benchmark/cache/`. The benchmark runner,
validator, and tests never fetch pull request metadata or discover issues automatically.
