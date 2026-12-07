from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from benchmark.core import archives, snapshot
from benchmark.core.dataset import GROUND_TRUTH_DEFINITION
from benchmark.tools.benchmark_case_labels import CASE_LABELS, REPOSITORIES

CACHE_ROOT = ROOT / "benchmark" / "cache"
DATASET_PATH = ROOT / "benchmark" / "data" / "dataset.json"
REPOSITORY_ID = "psf-requests"
VERIFICATION_STATUS = "evidence_checked"
VERIFICATION_METHOD = "api_and_patch_inspection"
EVIDENCE_CHECKED_ON = "2026-11-24"
REPOSITORY_INDEX = {
    f"{repo['owner']}/{repo['name']}": repo for repo in REPOSITORIES
}


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _repository_index(
    repositories: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    return {
        f"{repo['owner']}/{repo['name']}": repo for repo in repositories
    }


def api_root(repository: str, cache_root: Path | None = None) -> Path:
    owner, name = repository.split("/")
    root = Path(cache_root) if cache_root is not None else CACHE_ROOT
    return root / "api" / f"{owner}__{name}"


def build_issue(
    repository: str,
    issue_number: int,
    label: dict[str, Any],
    *,
    cache_root: Path | None = None,
    repository_index: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    owner, name = repository.split("/")
    repositories = (
        repository_index if repository_index is not None else REPOSITORY_INDEX
    )
    repository_id = repositories[repository]["id"]
    pr_number = label["pull_request"]
    root = api_root(repository, cache_root)
    issue = load_json(root / "issues" / f"{issue_number}.json")
    pull = load_json(root / "pulls" / f"{pr_number}.json")
    files = load_json(root / "files" / f"{pr_number}.json")
    changed_files = [item["filename"] for item in files]
    base_commit = pull["base"]["sha"]
    archive_root = Path(cache_root) if cache_root is not None else CACHE_ROOT
    archive_path = archives.archive_path(archive_root, owner, name, base_commit)
    archive_sha256 = archives.sha256_file(archive_path)

    with tempfile.TemporaryDirectory(prefix="repocompass-build-") as temporary:
        extracted = archives.extract_cached_archive(
            archive_path,
            Path(temporary),
            archive_sha256,
        )
        snapshot.validate_snapshot_paths(extracted, label["production"])

    classified = (
        set(label["production"])
        | set(label["documentation"])
        | set(label["test_only"])
        | set(label["unrelated"])
    )
    if classified != set(changed_files):
        raise SystemExit(
            f"{repository}#{issue_number}: changed files are not fully classified"
        )

    return {
        "id": f"{repository_id}-{issue_number}",
        "repository_id": repository_id,
        "number": issue_number,
        "title": issue["title"],
        "body": issue["body"],
        "url": issue["html_url"],
        "labels": [item["name"] for item in issue["labels"]],
        "state": issue["state"],
        "closed_at": issue["closed_at"][:10],
        "base_commit": base_commit,
        "archive_sha256": archive_sha256,
        "explicit_source_path_mentioned": label[
            "explicit_source_path_mentioned"
        ],
        "ground_truth_size": len(label["production"]),
        "cache_keys": {
            "base_archive": archives.archive_key(owner, name, base_commit),
        },
        "fix_pr": {
            "number": pr_number,
            "url": pull["html_url"],
            "merge_commit": pull["merge_commit_sha"],
            "changed_files": changed_files,
            "cache_keys": {
                "issue": f"github:{repository}#{issue_number}",
                "pull_request": f"github:{repository}#{pr_number}",
                "pull_request_files": f"github:{repository}#{pr_number}/files",
            },
        },
        "ground_truth": {
            "production_python_files": label["production"],
            "documentation_files": label["documentation"],
            "test_only_files": [
                {"path": path, "reason": reason}
                for path, reason in label["test_only"].items()
            ],
            "unrelated_files": [
                {"path": path, "reason": reason}
                for path, reason in label["unrelated"].items()
            ],
            "verification": {
                "verification_status": VERIFICATION_STATUS,
                "verification_method": VERIFICATION_METHOD,
                "evidence_checked_on": EVIDENCE_CHECKED_ON,
            },
        },
    }


def main(
    *,
    dataset_path: Path | None = None,
    cache_root: Path | None = None,
    case_labels: dict[str, dict[int, dict[str, Any]]] | None = None,
    repositories: list[dict[str, Any]] | None = None,
) -> int:
    labels = case_labels if case_labels is not None else CASE_LABELS
    repo_metadata = repositories if repositories is not None else REPOSITORIES
    repository_lookup = _repository_index(repo_metadata)
    target = Path(dataset_path) if dataset_path is not None else DATASET_PATH

    dataset = {
        "schema_version": 2,
        "method": {
            "candidate_limit": 3,
            "path_format": "posix-relative-to-repository-root",
            "ground_truth_definition": GROUND_TRUTH_DEFINITION,
        },
        "repositories": [
            {
                "id": repo["id"],
                "owner": repo["owner"],
                "name": repo["name"],
                "url": f"https://github.com/{repo['owner']}/{repo['name']}",
                "category": repo["category"],
                "default_branch": repo["default_branch"],
            }
            for repo in repo_metadata
        ],
        "issues": [
            build_issue(
                repository,
                issue_number,
                labels[repository][issue_number],
                cache_root=cache_root,
                repository_index=repository_lookup,
            )
            for repository in labels
            for issue_number in sorted(labels[repository])
        ],
    }
    target.write_text(
        json.dumps(dataset, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    try:
        display_path = target.relative_to(ROOT)
    except ValueError:
        display_path = Path(target.name)
    print(display_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
