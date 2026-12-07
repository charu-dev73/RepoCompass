import json
from pathlib import Path

import pytest

from benchmark.tests.factories import (
    synthetic_case_labels,
    synthetic_repositories,
    write_synthetic_api_cache,
)
from benchmark.tools.collect_benchmark_cases import (
    linked_issue_number,
    validate_issue_relationship,
)


@pytest.mark.parametrize(
    "body",
    [
        "Fixes #123",
        "fixes: #123",
        "fixed #123",
        "Closes #123.",
        "closed: #123",
        "Resolves #123",
        "resolved #123",
        "Fixes https://github.com/owner/repo/issues/123",
    ],
)
def test_standard_closing_style_reference_is_accepted(body):
    assert linked_issue_number(body) == "123"


@pytest.mark.parametrize(
    "body",
    [
        "",
        "Fixes part of #123",
        "Fixes unrelated text #123",
        "Refs #123",
        "Related #123",
        "See also #123",
        "Fixes issue #124",
        "Fixes#123",
        "Closes:related #123",
    ],
)
def test_non_standard_reference_is_rejected(body):
    assert linked_issue_number(body) != "123"


def test_mismatched_issue_number_is_rejected():
    with pytest.raises(SystemExit):
        validate_issue_relationship("owner/repo", 123, 1, "Fixes #124")


def test_partial_fix_exception_is_reported_for_exact_case():
    report = validate_issue_relationship(
        "pallets/werkzeug",
        3237,
        3238,
        "fixes part of #3237",
    )

    assert report == {
        "relationship_exception": {
            "type": "documented_partial_fix_exception",
            "repository": "pallets/werkzeug",
            "issue_number": 3237,
            "pull_request": 3238,
            "wording": "fixes part of #3237",
            "reason": (
                "PR explicitly identifies itself as fixing part of the issue but "
                "does not use a standard GitHub closing reference."
            ),
        }
    }


@pytest.mark.parametrize(
    ("repository", "issue_number", "pr_number", "body"),
    [
        ("pallets/werkzeug", 3238, 3238, "fixes part of #3238"),
        ("pallets/werkzeug", 3237, 3239, "fixes part of #3237"),
        ("pallets/jinja", 3237, 3238, "fixes part of #3237"),
        ("pallets/werkzeug", 3237, 3238, "Fixes part of #3237"),
        ("pallets/werkzeug", 3237, 3238, "fixes part of issue #3237"),
    ],
)
def test_similar_partial_fix_wording_is_rejected(
    repository,
    issue_number,
    pr_number,
    body,
):
    assert linked_issue_number(body) != str(issue_number)
    with pytest.raises(SystemExit):
        validate_issue_relationship(repository, issue_number, pr_number, body)


def test_standard_reference_is_accepted_for_exception_case():
    assert (
        validate_issue_relationship(
            "pallets/werkzeug",
            3237,
            3238,
            "Fixes #3237",
        )
        is None
    )


def test_synthetic_cached_cases_pass_strict_relationship_validation(tmp_path):
    case_labels = synthetic_case_labels()
    repositories = synthetic_repositories()
    cache_root = write_synthetic_api_cache(
        tmp_path / "cache",
        case_labels,
        repositories,
    )
    case_count = 0

    for repository, labels in case_labels.items():
        owner, name = repository.split("/")
        api_root = cache_root / "api" / f"{owner}__{name}"

        for issue_number, label in labels.items():
            pr_number = label["pull_request"]
            pull_path = api_root / "pulls" / f"{pr_number}.json"
            body = json.loads(pull_path.read_text(encoding="utf-8")).get("body") or ""
            assert validate_issue_relationship(
                repository,
                issue_number,
                pr_number,
                body,
            ) is None
            case_count += 1

    assert case_count == 4


@pytest.mark.private_data
def test_checked_in_cached_cases_pass_strict_relationship_validation():
    from benchmark.tools.benchmark_case_labels import CASE_LABELS

    root = Path(__file__).parents[1]
    case_count = 0

    for repository, labels in CASE_LABELS.items():
        owner, name = repository.split("/")
        api_root = root / "cache" / "api" / f"{owner}__{name}"

        for issue_number, label in labels.items():
            pr_number = label["pull_request"]
            pull_path = api_root / "pulls" / f"{pr_number}.json"
            body = json.loads(pull_path.read_text(encoding="utf-8")).get("body") or ""
            report = validate_issue_relationship(
                repository,
                issue_number,
                pr_number,
                body,
            )

            if repository == "pallets/werkzeug" and issue_number == 3237:
                assert report["relationship_exception"]["type"] == (
                    "documented_partial_fix_exception"
                )
            else:
                assert report is None
            case_count += 1

    assert case_count == 27


def test_collector_does_not_fetch_timeline_events():
    import inspect

    from benchmark.tools import collect_benchmark_cases as collector

    source = inspect.getsource(collector)
    assert "/timeline?" not in source


def test_benchmark_docs_do_not_use_removed_provenance_phrases():
    root = Path(__file__).parents[1]
    paths = (
        root / "README.md",
        root / "data" / "SCHEMA.md",
        root / "data" / "EXCLUSIONS.md",
    )

    for path in paths:
        text = path.read_text(encoding="utf-8").lower()
        assert "manually verified" not in text
        assert "held-out" not in text
        assert "held out" not in text

    for path in (root / "README.md", root / "data" / "SCHEMA.md"):
        assert "documented_partial_fix_exception" in path.read_text(encoding="utf-8")
