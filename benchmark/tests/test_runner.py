import json

import pytest

from benchmark.core.archives import archive_path
from benchmark.core.runner import _candidate_paths, run_benchmark
from benchmark.core.snapshot import SnapshotValidationError
from benchmark.tests.factories import (
    BASE_COMMIT,
    synthetic_dataset,
    write_dataset,
    write_synthetic_archive,
)


def test_candidate_paths_preserve_ranking_and_remove_duplicates():
    candidates = [
        {"path": "src/zebra.py"},
        {"path": "src/alpha.py"},
        {"path": "src/zebra.py"},
    ]

    assert _candidate_paths(candidates) == [
        "src/zebra.py",
        "src/alpha.py",
    ]


def test_candidate_paths_normalize_windows_separators():
    candidates = [
        {"path": "src\\zebra.py"},
        {"path": "src/zebra.py"},
        {"path": "docs\\guide.rst"},
    ]

    assert _candidate_paths(candidates) == [
        "src/zebra.py",
        "docs/guide.rst",
    ]


def prepare(tmp_path):
    cache_root = tmp_path / "cache"
    zip_path = archive_path(
        cache_root,
        "example-owner",
        "example-app",
        BASE_COMMIT,
    )
    archive_sha256 = write_synthetic_archive(zip_path)
    data = synthetic_dataset(archive_sha256)
    dataset_path = write_dataset(tmp_path / "dataset.json", data)
    return dataset_path, cache_root


def test_runner_uses_cached_archive_and_existing_mapper(tmp_path):
    dataset_path, cache_root = prepare(tmp_path)

    result = run_benchmark(dataset_path, cache_root)

    issue = result["issues"][0]
    assert issue["answered"] is True
    assert "src/app.py" in issue["candidate_paths"]
    assert issue["matched_files"] == ["src/app.py"]
    assert issue["hit"] is True
    assert issue["explicit_source_path_mentioned"] is True
    assert issue["ground_truth_size"] == 1
    assert issue["candidate_count"] == len(issue["candidate_paths"])
    assert issue["relevant_candidate_count"] == 1
    assert issue["hit_at_1"] is True
    assert issue["hit_at_3"] is True
    assert issue["python_files_analyzed"] == 3
    assert issue["ground_truth_counts"] == {
        "production_python_files": 1,
        "documentation_files": 1,
        "test_only_files": 1,
        "unrelated_files": 1,
    }


def test_runner_summary_uses_only_production_python_ground_truth(tmp_path):
    dataset_path, cache_root = prepare(tmp_path)

    result = run_benchmark(dataset_path, cache_root)
    summary = result["summary"]["repocompass"]

    assert summary["coverage"] == 100.0
    assert summary["top_3_hit_rate"] == 100.0
    assert result["per_repository"]["example-app"]["repocompass"]["hits"] == 1


def test_runner_does_not_call_docs_mapping(tmp_path):
    dataset_path, cache_root = prepare(tmp_path)

    result = run_benchmark(dataset_path, cache_root)
    issue = result["issues"][0]

    assert "documentation_files" not in issue
    assert "issue_doc_matches" not in issue


def test_runner_rejects_missing_ground_truth_path(tmp_path):
    dataset_path, cache_root = prepare(tmp_path)
    data = json.loads(dataset_path.read_text(encoding="utf-8"))
    data["issues"][0]["ground_truth"]["production_python_files"] = [
        "src/missing.py",
    ]
    data["issues"][0]["fix_pr"]["changed_files"].append("src/missing.py")
    missing_dataset_path = write_dataset(
        tmp_path / "dataset-missing.json",
        data,
    )

    with pytest.raises(SnapshotValidationError, match="missing"):
        run_benchmark(missing_dataset_path, cache_root)
