# RepoCompass benchmark infrastructure

This folder contains the isolated evaluation harness for RepoCompass issue-to-file
mapping. It does not modify the CLI, API, engine, root tests, or project configuration.

The dataset contains 27 evidence-checked cases from seven public Python repositories,
including three retained `psf/requests` pilot cases. Cached GitHub responses and
base-commit archives live under `benchmark/cache/` and are not committed as large
artifacts.

## Dataset availability

`benchmark/data/dataset.json` is not distributed. It contains 27 issue cases from
seven public Python repositories, including verbatim issue titles and bodies, and
that third-party text is not redistributed in this repository. The scripts in
`benchmark/tools/` were used to build it: `benchmark_case_labels.py` defines the
fixed repositories, issue/PR pairs, and ground-truth labels;
`collect_benchmark_cases.py` fetches and caches issue/PR JSON and base-commit
archives for all cases (with `collect_psf_requests_cases.py` as the earlier
pilot-only collector for the three `psf/requests` cases); and
`build_psf_requests_dataset.py` reads that cache and writes the full
`benchmark/data/dataset.json`. These scripts need an authenticated `gh` CLI and
network access when a cache entry is missing. Rebuilding is not covered by the test
suite.

The six `private_data` tests skip by default and require the local dataset and cache.
The checked-in `benchmark/report.json` is a historical result produced before
provenance tracking, is not reproducible from this repository without the private
dataset and cache, and must not be edited.

The seven source repositories and the licenses recorded in the cached API metadata
are:

- `psf/requests` - Apache-2.0
- `pallets/flask` - BSD-3-Clause
- `pallets/werkzeug` - BSD-3-Clause
- `pallets/jinja` - BSD-3-Clause
- `pydantic/pydantic` - MIT
- `pytest-dev/pytest` - MIT
- `urllib3/urllib3` - MIT

## Scope

- Validates a curated JSON dataset with the Python standard library.
- Reads cached repository archives pinned to a pull request base commit.
- Verifies that production ground-truth files exist in the extracted snapshot.
- Extracts archives with the existing `engine.fetch.extract_repo_zip`.
- Evaluates `engine.issue_mapping.map_issue_to_files(..., limit=3)`.
- Computes rank, precision, abstention, and stratification metrics for production
  Python files only.
- Computes a deterministic filename-keyword baseline for comparison.
- Writes deterministic JSON reports with no timestamps or machine-specific paths.

Documentation mapping, test-only changes, and unrelated changes are kept separate in
the dataset and are not mixed into the first score. There is no docs-mapping benchmark,
reading-path benchmark, optional hub-file baseline, network recorder, replay system,
dashboard, CI integration, or automatic issue discovery.

## Methodology

Changed files from merged fix pull requests are a proxy for maintainer-selected fix
locations. Standard cases require a GitHub closing-style reference in the merged PR
body: a `fix`/`close`/`resolve` variant, an optional colon, whitespace, then `#123` or
a GitHub issue URL. Generic references such as `Refs #123` and intervening text such as
`Fixes part of #123` are rejected by the standard matcher. One explicitly documented
partial-fix exception is retained: `pallets/werkzeug#3237` / PR `3238` has the exact
body wording `fixes part of #3237`; the collector records it as a
`documented_partial_fix_exception`. This benchmark measures whether RepoCompass points
toward files maintainers actually changed. It does not prove that those are the only
files useful to a beginner.

Case labels are fixed in the rebuild script before the mapper is run. Labels include
the ground-truth production Python files, whether the issue explicitly names a source
file path, and the ground-truth size. The runner never infers explicit path mentions.
`method.ground_truth_definition` records the merged-PR changed-file evidence and its
documented issue relationship; it does not claim that all 27 cases use standard
closing references, and it does not claim a manual review process.

Verification metadata records the evidence OpenCode inspected (cached GitHub API
records, pull request patches, and base-commit snapshots) on a fixed date. It does not
claim human review, and no reviewer identity or review date is stored.

Newly added files cannot be ground truth for a base-commit snapshot because they do not
exist in that snapshot. Every production ground-truth path must exist in the extracted
snapshot as a regular file. Missing paths abort the case.

Relevant files that were not changed by the merged fix PR produce false negatives. This
limitation is inherent to the changed-file proxy.

The 27 cases form an evaluation benchmark, not a fully independent evaluation dataset.
They include three retained `psf/requests` pilot cases carried forward from earlier
evaluation work and 24 newer cases from Flask, Pydantic, pytest, Werkzeug, Jinja, and
urllib3. The pilot cases are not claimed to be independent of earlier development or
mapper tuning. The candidate-selection rules in `data/EXCLUSIONS.md` apply to the 24
newer cases and were not applied retrospectively to the pilot cases. This benchmark is
small and not a statistically meaningful accuracy evaluation. No claim is made that all
27 cases were excluded from development or tuning.

Candidate selection rules for the 24 newer cases and recorded rejection reasons are
documented in `data/EXCLUSIONS.md`. Dataset fields are documented in `data/SCHEMA.md`.

## Layout

```text
benchmark/
  core/       benchmark implementation
  data/       dataset, exclusion log, and schema documentation
  cache/      cached GitHub responses and base-commit archives
  tools/      fixed-pair collection and dataset rebuild scripts
  tests/      synthetic tests with a strict no-network guard
  run.py      deterministic runner entry point
```

## Collection

The collection uses 27 fixed issue/PR pairs. The three retained pilot pairs are
`psf/requests` `6711`/`7315`, `7432`/`7433`, and `7375`/`7376`. The other 24 pairs
come from Flask, Pydantic, pytest, Werkzeug, Jinja, and urllib3. The collection script
uses the authenticated `gh` CLI, caches issue/PR/file JSON, downloads each PR
base-commit ZIP, and verifies that changed files exist in the base snapshot. The
issue-to-PR relationship is validated only from a standard closing-style reference in
the PR body (`fix`, `close`, or `resolve` variants followed by the issue number or issue
URL) or the single documented partial-fix exception identified above; timeline events
are not used. Labels for production/test-only classification and
explicit source-path mentions are stored in
`benchmark/tools/benchmark_case_labels.py`. The evidence-checked date is fixed in the
rebuild script, so rebuilding is deterministic and never derives a date from the system
clock.

Rebuild from cached data:

```bash
.venv/bin/python benchmark/tools/collect_benchmark_cases.py
.venv/bin/python benchmark/tools/build_psf_requests_dataset.py
```

The builder filename is retained for continuity, but the script now builds the full
dataset. The first command needs network access only when a cache entry is missing.
The runner, validator, and tests use cache data only.

## Commands

Run public benchmark tests:

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B -m pytest -p no:cacheprovider benchmark/tests -q
```

Public benchmark tests skip tests marked `private_data` and fail if they read the
checked-in dataset, exclusions file, cache, or debug repositories.

Run only private integrity tests from a local checkout that has the private artifacts:

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B -m pytest -p no:cacheprovider benchmark/tests -q --run-private-data -m private_data
```

Run the benchmark against a populated dataset and write to a new report path:

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B -m benchmark.run \
  --dataset benchmark/data/dataset.json \
  --cache benchmark/cache \
  --output benchmark/report.generated.json
```

Do not overwrite the historical `benchmark/report.json`. Omit `--output` to write the
deterministic JSON report to stdout.

Run the existing project suite:

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B -m pytest -p no:cacheprovider -q
```

## Metrics

All rates are percentages rounded to two decimals. Undefined rates are `null`, never
`0.0`.

For each evaluated issue, a hit means at least one returned candidate matches a
verified production Python ground-truth file. An answered issue returned at least one
candidate. An abstention returned none.

- `answer_rate` and `coverage`: answered issues divided by all evaluated issues.
- `hit_at_1`: issues with a correct first candidate divided by all evaluated issues.
- `hit_at_3` and `overall_hit_rate`: issues with a correct candidate in the top three
  divided by all evaluated issues.
- `answered_issue_hit_rate` and `top_3_hit_rate`: answered issues with a correct
  candidate divided by answered issues.
- `wrong_answer_rate`: answered issues with no correct candidate divided by answered
  issues.
- `candidate_precision`: relevant returned candidates divided by all returned
  candidates.
- `average_returned_candidates`: all returned candidates divided by all evaluated
  issues.
- `abstentions`: evaluated issues that returned no candidate.

Reports are stratified by one ground-truth production file versus two or three, and by
labeled explicit source-path mention versus no explicit mention.

Reports also record the dataset schema version, dataset SHA-256, benchmark version,
evaluated issue count, and the engine Git commit SHA when available. If Git metadata
cannot be read, the report says so instead of inventing a value.

Newly generated reports add a `provenance` object at schema version 2. It records the
Git HEAD, worktree state, tracked and staged diff SHA-256 values, relevant untracked
source files, a deterministic source-manifest SHA-256 over an explicit allowlist, the
runner entry point, a scoring-configuration hash, dataset identity, Python version,
raw requirement declarations in `declared_requirements`, and installed package versions
in `installed_dependencies`. Raw declarations are logical requirement lines from the
requirements files after backslash continuations are joined and safe inline comments are
stripped. They are not a validated PEP 508 representation; editable and VCS declarations
are preserved as written, and package names are extracted only when reliable. The
`declared_dependencies` field remains as a temporary schema-1 compatibility alias for
installed versions; it does not contain requirement declarations. Unavailable Git fields
are represented explicitly as `null` or `unknown`, and private dataset, cache, debug, and
generated report files are excluded from the manifest.

For engine timeout behavior, `download_repo_zip()` now uses its 30-second timeout for
both repository metadata and archive download requests. Direct `get_repo_info()` calls
retain their 10-second default.

The historical `benchmark/report.json` predates this provenance object. Its Git
provenance is incomplete: it records a commit SHA and dataset SHA-256 but no worktree
state, diff hashes, source manifest, runner configuration, or execution environment.
That missing information must not be inferred or backfilled.

## Network policy

Benchmark tests install a strict no-network guard. The runner never uses GitHub APIs or
`httpx`; it reads only the dataset and cached archives. Pull request metadata is never
fetched.
