import copy
import json
from pathlib import Path

import pytest

from benchmark.core.dataset import (
    GROUND_TRUTH_DEFINITION,
    DatasetValidationError,
    _exact_int,
    load_dataset,
    load_exclusions,
    validate_dataset,
    validate_exclusions,
)
from benchmark.tests.factories import synthetic_dataset, write_dataset


@pytest.mark.private_data
def test_checked_in_dataset_is_valid():
    path = Path(__file__).parents[1] / "data" / "dataset.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    validated = validate_dataset(data)

    assert validated["schema_version"] == 2
    assert [repo["id"] for repo in validated["repositories"]] == [
        "psf-requests",
        "pallets-flask",
        "pydantic-pydantic",
        "pytest-dev-pytest",
        "pallets-werkzeug",
        "pallets-jinja",
        "urllib3-urllib3",
    ]
    assert len(validated["issues"]) == 27
    assert [issue["id"] for issue in validated["issues"][:3]] == [
        "psf-requests-6711",
        "psf-requests-7375",
        "psf-requests-7432",
    ]
    assert len({issue["id"] for issue in validated["issues"]}) == 27


@pytest.mark.private_data
def test_checked_in_dataset_uses_evidence_checked_metadata():
    path = Path(__file__).parents[1] / "data" / "dataset.json"
    data = json.loads(path.read_text(encoding="utf-8"))

    for issue in data["issues"]:
        verification = issue["ground_truth"]["verification"]
        assert verification == {
            "verification_status": "evidence_checked",
            "verification_method": "api_and_patch_inspection",
            "evidence_checked_on": "2026-11-24",
        }
        assert "reviewer" not in verification
        assert "reviewed_at" not in verification


@pytest.mark.private_data
def test_checked_in_dataset_is_balanced_across_repositories_and_labels():
    path = Path(__file__).parents[1] / "data" / "dataset.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    issues = data["issues"]

    assert len({issue["repository_id"] for issue in issues}) == 7
    assert sum(issue["explicit_source_path_mentioned"] for issue in issues) == 10
    assert sum(issue["ground_truth_size"] == 1 for issue in issues) == 21
    assert sum(issue["ground_truth_size"] == 2 for issue in issues) == 5
    assert sum(issue["ground_truth_size"] == 3 for issue in issues) == 1


@pytest.mark.private_data
def test_checked_in_dataset_uses_documented_issue_relationship_definition():
    path = Path(__file__).parents[1] / "data" / "dataset.json"
    data = json.loads(path.read_text(encoding="utf-8"))

    assert data["method"]["ground_truth_definition"] == GROUND_TRUTH_DEFINITION
    assert GROUND_TRUTH_DEFINITION == (
        "merged fix PR changed files with documented issue relationships"
    )
    assert "manually verified" not in data["method"]["ground_truth_definition"]


def test_old_manual_verification_definition_is_rejected():
    data = synthetic_dataset("0" * 64)
    data["method"]["ground_truth_definition"] = (
        "merged fix PR changed files, manually verified"
    )

    with pytest.raises(DatasetValidationError) as exc_info:
        validate_dataset(data)

    assert "method.ground_truth_definition" in str(exc_info.value)


def test_evidence_checked_verification_is_accepted():
    data = synthetic_dataset("0" * 64)

    validated = validate_dataset(data)

    assert validated["issues"][0]["ground_truth"]["verification"] == {
        "verification_status": "evidence_checked",
        "verification_method": "api_and_patch_inspection",
        "evidence_checked_on": "2026-01-16",
    }


def test_validate_dataset_does_not_mutate_input():
    data = synthetic_dataset("0" * 64)
    original = copy.deepcopy(data)

    validate_dataset(data)

    assert data == original


def test_load_dataset(tmp_path):
    data = synthetic_dataset("0" * 64)
    path = write_dataset(tmp_path / "dataset.json", data)

    loaded = load_dataset(path)

    assert loaded["issues"][0]["id"] == "example-app-101"


def test_exact_int_accepts_integer():
    errors = []

    assert _exact_int(1, 1, "schema_version", errors) == 1
    assert errors == []


@pytest.mark.parametrize("value", [1.0, 3.0, True, False])
def test_exact_int_rejects_float_and_boolean_lookalikes(value):
    errors = []

    assert _exact_int(value, 1, "schema_version", errors) is None
    assert errors == ["schema_version: must be 1"]


def test_dataset_rejects_float_exact_int_fields():
    data = synthetic_dataset("0" * 64)
    data["schema_version"] = 2.0
    data["method"]["candidate_limit"] = 3.0

    with pytest.raises(DatasetValidationError) as exc_info:
        validate_dataset(data)

    message = str(exc_info.value)
    assert "schema_version: must be 2" in message
    assert "method.candidate_limit: must be 3" in message


def _invalid_schema_version(data):
    data["schema_version"] = 3


def _duplicate_repository_id(data):
    data["repositories"].append(copy.deepcopy(data["repositories"][0]))


def _invalid_base_commit(data):
    data["issues"][0]["base_commit"] = "not-a-sha"


def _invalid_archive_sha256(data):
    data["issues"][0]["archive_sha256"] = "0" * 40


def _non_normalized_path(data):
    data["issues"][0]["ground_truth"]["production_python_files"] = [
        "./src/app.py",
    ]


def _empty_production_ground_truth(data):
    data["issues"][0]["ground_truth"]["production_python_files"] = []


def _non_boolean_explicit_mention(data):
    data["issues"][0]["explicit_source_path_mentioned"] = "yes"


def _invalid_ground_truth_size(data):
    data["issues"][0]["ground_truth_size"] = 4


def _mismatched_ground_truth_size(data):
    data["issues"][0]["ground_truth_size"] = 2


def _missing_explicit_mention(data):
    del data["issues"][0]["explicit_source_path_mentioned"]


def _missing_ground_truth_size(data):
    del data["issues"][0]["ground_truth_size"]


def _duplicate_ground_truth_category(data):
    data["issues"][0]["ground_truth"]["documentation_files"] = ["src/app.py"]


def _manually_verified_status(data):
    verification = data["issues"][0]["ground_truth"]["verification"]
    verification["verification_status"] = "manually_verified"


def _reviewer_field(data):
    verification = data["issues"][0]["ground_truth"]["verification"]
    verification["reviewer"] = "reviewer-name"


def _reviewed_at_field(data):
    verification = data["issues"][0]["ground_truth"]["verification"]
    verification["reviewed_at"] = "2026-11-24"


def _invalid_evidence_date(data):
    verification = data["issues"][0]["ground_truth"]["verification"]
    verification["evidence_checked_on"] = "11/24/2026"


def _missing_evidence_date(data):
    verification = data["issues"][0]["ground_truth"]["verification"]
    del verification["evidence_checked_on"]


def _unknown_verification_key(data):
    verification = data["issues"][0]["ground_truth"]["verification"]
    verification["extra"] = True


def _non_string_verification_status(data):
    verification = data["issues"][0]["ground_truth"]["verification"]
    verification["verification_status"] = 123


def _unknown_repository(data):
    data["issues"][0]["repository_id"] = "missing-repo"


def _wrong_archive_key(data):
    data["issues"][0]["cache_keys"]["base_archive"] = "wrong-key"


@pytest.mark.parametrize(
    "mutation",
    [
        _invalid_schema_version,
        _duplicate_repository_id,
        _invalid_base_commit,
        _invalid_archive_sha256,
        _non_normalized_path,
        _empty_production_ground_truth,
        _non_boolean_explicit_mention,
        _invalid_ground_truth_size,
        _mismatched_ground_truth_size,
        _missing_explicit_mention,
        _missing_ground_truth_size,
        _duplicate_ground_truth_category,
        _manually_verified_status,
        _reviewer_field,
        _reviewed_at_field,
        _invalid_evidence_date,
        _missing_evidence_date,
        _unknown_verification_key,
        _non_string_verification_status,
        _unknown_repository,
        _wrong_archive_key,
    ],
)
def test_invalid_dataset_entries_are_rejected(tmp_path, mutation):
    data = synthetic_dataset("0" * 64)
    mutation(data)
    path = write_dataset(tmp_path / "dataset.json", data)

    with pytest.raises(DatasetValidationError):
        load_dataset(path)


def test_invalid_json_is_rejected(tmp_path):
    path = tmp_path / "dataset.json"
    path.write_text("{", encoding="utf-8")

    with pytest.raises(DatasetValidationError):
        load_dataset(path)


@pytest.mark.private_data
def test_checked_in_exclusions_file_is_valid():
    path = Path(__file__).parents[1] / "data" / "exclusions.json"

    validated = load_exclusions(path)

    assert validated["schema_version"] == 2
    assert len(validated["rejected_candidates"]) == 9
    assert all(
        entry["evidence_checked_on"] == "2026-11-24"
        for entry in validated["rejected_candidates"]
    )


def test_exclusions_accept_valid_entry():
    data = {
        "schema_version": 2,
        "rejected_candidates": [
            {
                "id": "owner-repo-123",
                "repository": "owner/repo",
                "issue_number": 123,
                "reason": "Generated file only.",
                "evidence_checked_on": "2026-01-15",
            },
        ],
    }

    validated = validate_exclusions(data)

    assert validated["rejected_candidates"][0]["id"] == "owner-repo-123"


def test_exclusions_reject_missing_reason():
    data = {
        "schema_version": 2,
        "rejected_candidates": [
            {
                "id": "owner-repo-123",
                "repository": "owner/repo",
                "issue_number": 123,
                "reason": "",
                "evidence_checked_on": "2026-01-15",
            },
        ],
    }

    with pytest.raises(DatasetValidationError) as exc_info:
        validate_exclusions(data)

    assert "reason: must not be empty" in str(exc_info.value)


def test_exclusions_reject_duplicate_ids():
    entry = {
        "id": "owner-repo-123",
        "repository": "owner/repo",
        "issue_number": 123,
        "reason": "Generated file only.",
        "evidence_checked_on": "2026-01-15",
    }

    with pytest.raises(DatasetValidationError) as exc_info:
        validate_exclusions({
            "schema_version": 2,
            "rejected_candidates": [entry, entry],
        })

    assert "is duplicated" in str(exc_info.value)


@pytest.mark.parametrize("field", ["reviewer", "reviewed_at", "extra"])
def test_exclusions_reject_forbidden_and_unknown_keys(field):
    entry = {
        "id": "owner-repo-123",
        "repository": "owner/repo",
        "issue_number": 123,
        "reason": "Generated file only.",
        "evidence_checked_on": "2026-01-15",
        field: "value",
    }

    with pytest.raises(DatasetValidationError):
        validate_exclusions({
            "schema_version": 2,
            "rejected_candidates": [entry],
        })


def test_exclusions_reject_invalid_evidence_date():
    entry = {
        "id": "owner-repo-123",
        "repository": "owner/repo",
        "issue_number": 123,
        "reason": "Generated file only.",
        "evidence_checked_on": "01/15/2026",
    }

    with pytest.raises(DatasetValidationError):
        validate_exclusions({
            "schema_version": 2,
            "rejected_candidates": [entry],
        })
