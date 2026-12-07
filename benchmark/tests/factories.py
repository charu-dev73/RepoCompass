import hashlib
import json
import zipfile
from pathlib import Path
from typing import Any, Callable

from benchmark.core.archives import archive_path
from benchmark.core.dataset import GROUND_TRUTH_DEFINITION

BASE_COMMIT = "1" * 40
MERGE_COMMIT = "2" * 40
SECOND_BASE_COMMIT = "3" * 40
SECOND_MERGE_COMMIT = "4" * 40
ARCHIVE_ROOT = "example-app-1111111"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_zip(path: Path, files: dict[str, str]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, content)
    return path


def synthetic_files(archive_root: str = ARCHIVE_ROOT) -> dict[str, str]:
    return {
        f"{archive_root}/src/app.py": (
            'def refresh_token():\n'
            '    """Refresh an authentication token."""\n'
            "    pass\n"
        ),
        f"{archive_root}/src/helper.py": (
            "def helper():\n"
            "    pass\n"
        ),
        f"{archive_root}/tests/test_app.py": (
            "def test_app():\n"
            "    pass\n"
        ),
        f"{archive_root}/docs/app.rst": "Application docs\n",
        f"{archive_root}/pyproject.toml": "[project]\n",
    }


def write_synthetic_archive(
    path: Path,
    archive_root: str = ARCHIVE_ROOT,
) -> str:
    archive_path = write_zip(path, synthetic_files(archive_root))
    return sha256_bytes(archive_path.read_bytes())


def synthetic_dataset(
    archive_sha256: str,
    *,
    owner: str = "example-owner",
    repo: str = "example-app",
    issue_id: str = "example-app-101",
    base_commit: str = BASE_COMMIT,
) -> dict[str, Any]:
    archive_key = f"{owner.lower()}__{repo.lower()}__{base_commit}"
    return {
        "schema_version": 2,
        "method": {
            "candidate_limit": 3,
            "path_format": "posix-relative-to-repository-root",
            "ground_truth_definition": GROUND_TRUTH_DEFINITION,
        },
        "repositories": [
            {
                "id": repo,
                "owner": owner,
                "name": repo,
                "url": f"https://github.com/{owner}/{repo}",
                "category": "application",
                "default_branch": "main",
            },
        ],
        "issues": [
            {
                "id": issue_id,
                "repository_id": repo,
                "number": 101,
                "title": "Token refresh fails",
                "body": (
                    "The `refresh_token` function in `src/app.py` fails."
                ),
                "url": f"https://github.com/{owner}/{repo}/issues/101",
                "labels": ["bug"],
                "state": "closed",
                "closed_at": "2026-01-15",
                "base_commit": base_commit,
                "archive_sha256": archive_sha256,
                "explicit_source_path_mentioned": True,
                "ground_truth_size": 1,
                "cache_keys": {"base_archive": archive_key},
                "fix_pr": {
                    "number": 102,
                    "url": f"https://github.com/{owner}/{repo}/pull/102",
                    "merge_commit": MERGE_COMMIT,
                    "changed_files": [
                        "src/app.py",
                        "src/helper.py",
                        "tests/test_app.py",
                        "docs/app.rst",
                        "pyproject.toml",
                    ],
                    "cache_keys": {
                        "issue": "issue-101",
                        "pull_request": "pull-102",
                        "pull_request_files": "pull-102-files",
                    },
                },
                "ground_truth": {
                    "production_python_files": ["src/app.py"],
                    "documentation_files": ["docs/app.rst"],
                    "test_only_files": [
                        {
                            "path": "tests/test_app.py",
                            "reason": "test-only change",
                        },
                    ],
                    "unrelated_files": [
                        {
                            "path": "pyproject.toml",
                            "reason": "packaging change",
                        },
                    ],
                    "verification": {
                        "verification_status": "evidence_checked",
                        "verification_method": "api_and_patch_inspection",
                        "evidence_checked_on": "2026-01-16",
                    },
                },
            },
        ],
    }


def write_dataset(path: Path, data: dict[str, Any]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def mutate_dataset(
    data: dict[str, Any],
    mutation: Callable[[dict[str, Any]], None],
) -> dict[str, Any]:
    return mutation(data)


def synthetic_exclusions() -> dict[str, Any]:
    return {
        "schema_version": 2,
        "rejected_candidates": [
            {
                "id": "example-owner-example-app-one-999",
                "repository": "example-owner/example-app-one",
                "issue_number": 999,
                "reason": "Synthetic generated file only.",
                "evidence_checked_on": "2026-01-15",
            },
        ],
    }


def synthetic_repositories() -> list[dict[str, Any]]:
    return [
        {
            "id": "example-app-one",
            "owner": "example-owner",
            "name": "example-app-one",
            "category": "application",
            "default_branch": "main",
        },
        {
            "id": "example-app-two",
            "owner": "example-owner",
            "name": "example-app-two",
            "category": "library",
            "default_branch": "main",
        },
    ]


def synthetic_case_labels() -> dict[str, dict[int, dict[str, Any]]]:
    def label(
        pull_request: int,
        explicit_source_path_mentioned: bool,
    ) -> dict[str, Any]:
        return {
            "pull_request": pull_request,
            "explicit_source_path_mentioned": explicit_source_path_mentioned,
            "production": ["src/app.py"],
            "documentation": ["docs/app.rst"],
            "test_only": {"tests/test_app.py": "synthetic test-only change"},
            "unrelated": {"pyproject.toml": "synthetic packaging change"},
        }

    return {
        "example-owner/example-app-one": {
            101: label(102, True),
            201: label(202, False),
        },
        "example-owner/example-app-two": {
            301: label(302, True),
            401: label(402, False),
        },
    }


def _synthetic_base_commit(issue_number: int) -> str:
    if issue_number % 200 < 100:
        return BASE_COMMIT
    return SECOND_BASE_COMMIT


def _synthetic_merge_commit(pull_request: int) -> str:
    if pull_request % 2 == 0:
        return MERGE_COMMIT
    return SECOND_MERGE_COMMIT


def write_synthetic_api_cache(
    cache_root: Path,
    case_labels: dict[str, dict[int, dict[str, Any]]] | None = None,
    repositories: list[dict[str, Any]] | None = None,
) -> Path:
    cache_root = Path(cache_root)
    labels = case_labels if case_labels is not None else synthetic_case_labels()
    metadata = repositories if repositories is not None else synthetic_repositories()
    repo_lookup = {
        f"{repo['owner']}/{repo['name']}": repo for repo in metadata
    }

    for repository, issues in labels.items():
        owner, name = repository.split("/")
        repo = repo_lookup[repository]
        api_root = cache_root / "api" / f"{owner}__{name}"
        for issue_number, label in issues.items():
            pull_request = label["pull_request"]
            base_commit = _synthetic_base_commit(issue_number)
            merge_commit = _synthetic_merge_commit(pull_request)
            changed_files = (
                list(label["production"])
                + list(label["documentation"])
                + list(label["test_only"])
                + list(label["unrelated"])
            )
            issue_payload = {
                "title": f"Synthetic issue {issue_number}",
                "body": f"Fixes #{issue_number}",
                "html_url": (
                    f"https://github.com/{owner}/{name}/"
                    f"issues/{issue_number}"
                ),
                "labels": [{"name": "synthetic"}],
                "state": "closed",
                "closed_at": "2026-01-15T00:00:00Z",
            }
            pull_payload = {
                "base": {"sha": base_commit},
                "body": f"Fixes #{issue_number}",
                "html_url": (
                    f"https://github.com/{owner}/{name}/"
                    f"pull/{pull_request}"
                ),
                "merge_commit_sha": merge_commit,
            }
            files_payload = [
                {"filename": path}
                for path in sorted(changed_files)
            ]
            write_dataset(
                api_root / "issues" / f"{issue_number}.json",
                issue_payload,
            )
            write_dataset(
                api_root / "pulls" / f"{pull_request}.json",
                pull_payload,
            )
            write_dataset(
                api_root / "files" / f"{pull_request}.json",
                files_payload,
            )
            zip_path = archive_path(
                cache_root,
                repo["owner"],
                repo["name"],
                base_commit,
            )
            archive_root = f"{name}-{base_commit[:7]}"
            write_synthetic_archive(zip_path, archive_root)

    return cache_root
