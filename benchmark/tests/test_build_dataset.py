import json

from benchmark.core.dataset import GROUND_TRUTH_DEFINITION, validate_dataset
from benchmark.tests.factories import (
    synthetic_case_labels,
    synthetic_repositories,
    write_synthetic_api_cache,
)
from benchmark.tools import build_psf_requests_dataset as builder


EXPECTED_VERIFICATION = {
    "verification_status": "evidence_checked",
    "verification_method": "api_and_patch_inspection",
    "evidence_checked_on": "2026-11-24",
}


def _build(tmp_path, target):
    cache_root = tmp_path / "cache"
    case_labels = synthetic_case_labels()
    repositories = synthetic_repositories()
    write_synthetic_api_cache(cache_root, case_labels, repositories)

    assert builder.main(
        dataset_path=target,
        cache_root=cache_root,
        case_labels=case_labels,
        repositories=repositories,
    ) == 0
    return target.read_text(encoding="utf-8")


def test_generated_dataset_uses_evidence_checked_metadata(tmp_path):
    target = tmp_path / "dataset.json"
    _build(tmp_path, target)

    data = json.loads(target.read_text(encoding="utf-8"))
    validated = validate_dataset(data)
    assert data["method"]["ground_truth_definition"] == GROUND_TRUTH_DEFINITION
    assert len(validated["issues"]) == 4
    for issue in validated["issues"]:
        verification = issue["ground_truth"]["verification"]
        assert verification == EXPECTED_VERIFICATION
        assert "reviewer" not in verification
        assert "reviewed_at" not in verification


def test_generated_dataset_is_deterministic(tmp_path):
    first = _build(tmp_path, tmp_path / "first.json")
    second = _build(tmp_path, tmp_path / "second.json")

    assert first == second
