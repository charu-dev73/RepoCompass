import hashlib
import json
from pathlib import Path

from benchmark.core.dataset import GROUND_TRUTH_DEFINITION
from benchmark.core.report import build_report, render_report
from benchmark.core.runner import run_benchmark
from benchmark.run import main
from benchmark.tests.factories import (
    BASE_COMMIT,
    synthetic_dataset,
    write_dataset,
)

from benchmark.core.archives import archive_path
from benchmark.tests.factories import write_synthetic_archive


def prepare(tmp_path):
    cache_root = tmp_path / "cache"
    zip_path = archive_path(
        cache_root,
        "example-owner",
        "example-app",
        BASE_COMMIT,
    )
    archive_sha256 = write_synthetic_archive(zip_path)
    dataset_path = write_dataset(
        tmp_path / "dataset.json",
        synthetic_dataset(archive_sha256),
    )
    return dataset_path, cache_root


def test_report_output_is_deterministic(tmp_path):
    dataset_path, cache_root = prepare(tmp_path)

    first = render_report(run_benchmark(dataset_path, cache_root))
    second = render_report(run_benchmark(dataset_path, cache_root))

    report = json.loads(first)

    assert first == second
    assert "generated_at" not in first
    assert str(tmp_path) not in first
    assert report["schema_version"] == 2
    assert report["provenance"]["schema_version"] == 2
    assert report["provenance"]["status"] in {"complete", "partial"}
    assert report["provenance"]["runner"]["entrypoint"] == "benchmark.run:main"
    assert report["provenance"]["runner"]["configuration_sha256"]
    assert report["provenance"]["dataset"]["schema_version"] == 2
    assert (
        report["provenance"]["dataset"]["sha256"]
        == report["reproducibility"]["dataset_sha256"]
    )
    environment = report["provenance"]["environment"]
    assert environment["declared_requirements"] == [
        "httpx==0.28.1",
        "gunicorn==23.0.0",
        "pytest==9.1.1",
    ]
    assert set(environment["installed_dependencies"]) == {
        "httpx",
        "gunicorn",
        "pytest",
    }
    assert (
        environment["declared_dependencies"]
        == environment["installed_dependencies"]
    )
    assert report["summary"]["repocompass"]["coverage"] == 100.0
    assert report["reproducibility"]["benchmark_version"] == "1"
    assert report["reproducibility"]["dataset_version"] == 2
    assert report["reproducibility"]["evaluated_issues"] == 1
    assert report["reproducibility"]["dataset_sha256"] == hashlib.sha256(
        dataset_path.read_bytes()
    ).hexdigest()
    assert report["reproducibility"]["engine_git_commit"]["status"] in {
        "available",
        "unavailable",
    }
    assert (
        report["stratified"]["by_ground_truth_size"]["one"]["repocompass"][
            "hits"
        ]
        == 1
    )
    assert (
        report["stratified"]["by_explicit_source_path_mentioned"]["explicit"][
            "repocompass"
        ]["hits"]
        == 1
    )


def test_empty_dataset_report_has_null_metrics(tmp_path):
    dataset_path = write_dataset(
        tmp_path / "dataset.json",
        {
            "schema_version": 2,
            "method": {
                "candidate_limit": 3,
                "path_format": "posix-relative-to-repository-root",
                "ground_truth_definition": GROUND_TRUTH_DEFINITION,
            },
            "repositories": [],
            "issues": [],
        },
    )

    result = run_benchmark(dataset_path, tmp_path / "cache")

    assert result["summary"]["repocompass"]["coverage"] is None
    assert result["summary"]["repocompass"]["top_3_hit_rate"] is None
    assert result["issues"] == []
    assert result["reproducibility"]["dataset_version"] == 2
    assert result["reproducibility"]["evaluated_issues"] == 0
    assert result["stratified"]["by_ground_truth_size"]["one"][
        "repocompass"
    ]["issues"] == 0


def test_runner_cli_writes_deterministic_report(tmp_path):
    dataset_path, cache_root = prepare(tmp_path)
    output_path = tmp_path / "report.json"

    assert main([
        "--dataset",
        str(dataset_path),
        "--cache",
        str(cache_root),
        "--output",
        str(output_path),
    ]) == 0

    assert output_path.read_text(encoding="utf-8") == render_report(
        run_benchmark(dataset_path, cache_root)
    )


def test_report_without_provenance_keeps_legacy_schema(tmp_path):
    data = synthetic_dataset("0" * 64)
    metadata = {
        "benchmark_version": "1",
        "dataset_version": 2,
        "dataset_sha256": "0" * 64,
        "engine_git_commit": {"status": "unavailable", "sha": None},
        "evaluated_issues": 0,
    }

    report = build_report(data, [], metadata)

    assert report["schema_version"] == 2
    assert report["reproducibility"] == metadata
    assert "provenance" not in report


def test_build_report_preserves_legacy_provenance_schema():
    data = synthetic_dataset("0" * 64)
    legacy_provenance = {
        "schema_version": 1,
        "status": "partial",
        "environment": {
            "python_version": "3.0.0",
            "declared_dependencies": {"httpx": "0.28.1"},
        },
    }
    metadata = {
        "benchmark_version": "1",
        "dataset_version": 2,
        "dataset_sha256": "0" * 64,
        "engine_git_commit": {"status": "unavailable", "sha": None},
        "evaluated_issues": 0,
        "provenance": legacy_provenance,
    }

    report = build_report(data, [], metadata)

    assert report["schema_version"] == 2
    assert report["provenance"] == legacy_provenance


def test_historical_report_remains_legacy():
    path = Path(__file__).parents[1] / "report.json"
    report_bytes = path.read_bytes()
    historical = json.loads(report_bytes)

    assert hashlib.sha256(report_bytes).hexdigest() == (
        "046f72d472faeee2ba0ca4c4189f7e5c4523d244fc86ed2e99ff9d9e6d6a3208"
    )
    assert historical["schema_version"] == 2
    assert historical["dataset_schema_version"] == 2
    assert len(historical["issues"]) == 27
    assert historical["reproducibility"]["evaluated_issues"] == 27
    assert historical["reproducibility"]["engine_git_commit"]["status"] in {
        "available",
        "unavailable",
    }
    assert "provenance" not in historical
    assert "source_manifest" not in historical["reproducibility"]
    assert not ({"title", "body", "url", "html_url"} & set(historical))
