# Dataset schema

`benchmark/data/dataset.json` contains 27 evidence-checked cases from seven public Python
repositories. This document describes the schema enforced by `benchmark/core/dataset.py`.

## Top level

| Field | Type | Requirement |
|---|---|---|
| `schema_version` | integer | Must be `2` |
| `method.candidate_limit` | integer | Must be `3` |
| `method.path_format` | string | Must be `posix-relative-to-repository-root` |
| `method.ground_truth_definition` | string | Must be `merged fix PR changed files with documented issue relationships` |
| `repositories` | array | Repository objects; may be empty |
| `issues` | array | Issue objects; may be empty |

## Repository

| Field | Type | Requirement |
|---|---|---|
| `id` | string | Non-empty and unique |
| `owner` | string | GitHub owner characters only |
| `name` | string | GitHub repository characters only |
| `url` | string | `https://github.com/<owner>/<name>` |
| `category` | string | `application`, `library`, `cli_tool`, or `other` |
| `default_branch` | string | Non-empty branch name |

## Issue

| Field | Type | Requirement |
|---|---|---|
| `id` | string | Non-empty and unique |
| `repository_id` | string | References a repository `id` |
| `number` | integer | Positive issue number |
| `title` | string | Non-empty issue title |
| `body` | string | Issue body; may be empty |
| `url` | string | Canonical GitHub issue URL |
| `labels` | array of strings | Labels captured with the issue |
| `state` | string | Must be `closed` |
| `closed_at` | string or null | ISO date or `null` |
| `base_commit` | string | 40 lowercase hex characters from the fix PR base |
| `archive_sha256` | string | 64 lowercase hex characters for the cached ZIP |
| `explicit_source_path_mentioned` | boolean | Evidence-checked; `true` only when the issue text names a source file path |
| `ground_truth_size` | integer | Integer from `1` to `3`; must equal the number of production Python ground-truth files |
| `cache_keys.base_archive` | string | Deterministic archive cache identity |
| `fix_pr.number` | integer | Positive PR number |
| `fix_pr.url` | string | Canonical GitHub pull URL |
| `fix_pr.merge_commit` | string | 40 lowercase hex characters |
| `fix_pr.changed_files` | array of strings | Normalized repository-relative files |
| `fix_pr.cache_keys.issue` | string | Provenance key for captured issue data |
| `fix_pr.cache_keys.pull_request` | string | Provenance key for captured PR data |
| `fix_pr.cache_keys.pull_request_files` | string | Provenance key for captured PR file data |

`explicit_source_path_mentioned` is never inferred from issue text by the runner. It
is fixed in the case-label module before the mapper is run. A module name such as
`jinja2.utils` or an unrelated test path does not count as a source file path.

## Ground truth

Ground truth keeps four disjoint categories:

| Field | Type | Requirement |
|---|---|---|
| `production_python_files` | array of strings | At least one production `.py` file |
| `documentation_files` | array of strings | Documentation files; excluded from the first score |
| `test_only_files` | array of objects | `path` and `reason`; excluded from the first score |
| `unrelated_files` | array of objects | `path` and `reason`; excluded from the first score |
| `verification.verification_status` | string | Must equal `evidence_checked` |
| `verification.verification_method` | string | Must equal `api_and_patch_inspection` |
| `verification.evidence_checked_on` | string | `YYYY-MM-DD` |

The `verification` object must contain exactly those three keys. `reviewer` and
`reviewed_at` are forbidden, as are any unknown keys. Incorrect types are rejected.
`evidence_checked_on` records when evidence was inspected by OpenCode against cached
GitHub API records, pull request patches, and base-commit snapshots. It is not a record
of human review, and no human-review workflow is implemented.

Ground truth is established from changed files in a merged fix pull request with a
documented issue relationship. For 26 cases, the PR body contains a standard GitHub
closing-style reference: a `fix`/`close`/`resolve` variant, an optional colon,
whitespace, then `#123` or a GitHub issue URL. One retained exception is
`pallets/werkzeug#3237` / PR `3238`, whose exact body wording `fixes part of #3237` is
recorded by the collector as a `documented_partial_fix_exception`; it is not accepted as
a standard closing reference. The fixed `method.ground_truth_definition` records the
changed-file evidence without claiming that all 27 cases use standard closing references
or that human review occurred. Generic references such as `Refs #123` or `Related #123`,
and intervening text such as `Fixes part of #123`, are rejected by the standard matcher.
This remains a changed-file proxy: relevant files not changed by the merged PR are not
credited as ground truth.

All ground-truth paths must be normalized POSIX paths relative to the repository root.
No path may appear in more than one ground-truth category. Every ground-truth path must
appear in `fix_pr.changed_files`.

Before evaluation, every `production_python_files` path must also exist as a regular
file inside the extracted base-commit snapshot. Missing paths, non-normalized paths,
and paths that resolve outside the repository root abort the case. Newly added files
cannot be ground truth for a base-commit snapshot because they do not exist in that
snapshot.

The first metric evaluates `production_python_files` only. Documentation mapping,
test-only files, and unrelated files remain separate and are not scored yet.

Rejected candidate issues are recorded in `benchmark/data/exclusions.json`, documented
in `benchmark/data/EXCLUSIONS.md`, and validated by `validate_exclusions()` in
`benchmark/core/dataset.py`.
