from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from engine.discover import find_python_files
from engine.issue_mapping import map_issue_to_files
from engine.parse import parse_files

from benchmark.core import (
    archives,
    baselines,
    dataset,
    report,
    reproducibility,
    snapshot,
)


def _candidate_paths(candidates: list[dict[str, Any]]) -> list[str]:
    paths: list[str] = []
    seen: set[str] = set()

    for candidate in candidates:
        path = str(candidate["path"]).replace("\\", "/")
        if path in seen:
            continue
        seen.add(path)
        paths.append(path)

    return paths


def evaluate_issue(
    issue: dict[str, Any],
    repo: dict[str, Any],
    cache_root: Path,
    limit: int,
) -> dict[str, Any]:
    zip_path = archives.archive_path(
        cache_root,
        repo["owner"],
        repo["name"],
        issue["base_commit"],
    )

    with tempfile.TemporaryDirectory(prefix="repocompass-bench-") as temporary:
        root = archives.extract_cached_archive(
            zip_path,
            Path(temporary),
            issue["archive_sha256"],
        )
        snapshot.validate_snapshot_paths(
            root,
            issue["ground_truth"]["production_python_files"],
        )
        discovery = find_python_files(root)
        files = parse_files(root, discovery.python_files)

    candidates = map_issue_to_files(issue, files, limit=limit)
    baseline_candidates = baselines.filename_keyword_candidates(
        issue,
        files,
        limit=limit,
    )

    candidate_paths = _candidate_paths(candidates)
    baseline_paths = _candidate_paths(baseline_candidates)
    ground_truth = issue["ground_truth"]["production_python_files"]
    truth_set = set(ground_truth)
    relevant_candidates = [path for path in candidate_paths if path in truth_set]
    baseline_relevant_candidates = [
        path for path in baseline_paths if path in truth_set
    ]
    matched_files = sorted(set(relevant_candidates))
    baseline_matched_files = sorted(set(baseline_relevant_candidates))

    return {
        "id": issue["id"],
        "repository_id": repo["id"],
        "issue_number": issue["number"],
        "base_commit": issue["base_commit"],
        "archive_key": issue["cache_keys"]["base_archive"],
        "explicit_source_path_mentioned": issue[
            "explicit_source_path_mentioned"
        ],
        "ground_truth_size": issue["ground_truth_size"],
        "python_files_analyzed": len(files),
        "answered": bool(candidate_paths),
        "candidate_paths": candidate_paths,
        "candidate_count": len(candidate_paths),
        "relevant_candidate_count": len(relevant_candidates),
        "matched_files": matched_files,
        "hit_at_1": bool(candidate_paths and candidate_paths[0] in truth_set),
        "hit_at_3": bool(matched_files),
        "hit": bool(matched_files),
        "baseline_answered": bool(baseline_paths),
        "baseline_candidate_paths": baseline_paths,
        "baseline_candidate_count": len(baseline_paths),
        "baseline_relevant_candidate_count": len(baseline_relevant_candidates),
        "baseline_matched_files": baseline_matched_files,
        "baseline_hit_at_1": bool(
            baseline_paths and baseline_paths[0] in truth_set
        ),
        "baseline_hit_at_3": bool(baseline_matched_files),
        "baseline_hit": bool(baseline_matched_files),
        "ground_truth_counts": {
            key: len(value)
            for key, value in issue["ground_truth"].items()
            if isinstance(value, list)
        },
    }


def run_benchmark(
    dataset_path: Path,
    cache_root: Path,
) -> dict[str, Any]:
    data = dataset.load_dataset(Path(dataset_path))
    limit = data["method"]["candidate_limit"]
    issue_results = [
        evaluate_issue(issue, repo, Path(cache_root), limit)
        for issue, repo in dataset.iter_issues(data)
    ]
    issue_results.sort(key=lambda result: result["id"])
    metadata = reproducibility.collect(
        Path(dataset_path),
        data["schema_version"],
        len(issue_results),
        method=data["method"],
    )
    return report.build_report(data, issue_results, metadata)
