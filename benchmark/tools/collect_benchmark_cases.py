from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from benchmark.core import archives
from benchmark.tools.benchmark_case_labels import CASE_LABELS

CACHE_ROOT = ROOT / "benchmark" / "cache"
JSON_TIMEOUT_SECONDS = 30.0
ARCHIVE_TIMEOUT_SECONDS = 120.0


class CollectionError(RuntimeError):
    """Raised when benchmark collection cannot complete safely."""


CLOSING_REFERENCE_PATTERN = re.compile(
    r"\b(?:fix|fixes|fixed|close|closes|closed|resolve|resolves|resolved)\b"
    r":?\s+(?:#(\d+)|https?://github\.com/[A-Za-z0-9._-]+/"
    r"[A-Za-z0-9._-]+/issues/(\d+))",
    re.IGNORECASE,
)
PARTIAL_FIX_EXCEPTIONS = {
    ("pallets/werkzeug", 3237, 3238): "fixes part of #3237",
}


def linked_issue_number(pull_body: str | None) -> str | None:
    match = CLOSING_REFERENCE_PATTERN.search(pull_body or "")
    if match is None:
        return None
    return match.group(1) or match.group(2)


def partial_fix_exception(
    repository: str,
    issue_number: int,
    pr_number: int,
    pull_body: str | None,
) -> dict | None:
    wording = PARTIAL_FIX_EXCEPTIONS.get((repository, issue_number, pr_number))
    if wording is None or wording not in (pull_body or ""):
        return None
    return {
        "type": "documented_partial_fix_exception",
        "repository": repository,
        "issue_number": issue_number,
        "pull_request": pr_number,
        "wording": wording,
        "reason": (
            "PR explicitly identifies itself as fixing part of the issue but "
            "does not use a standard GitHub closing reference."
        ),
    }


def validate_issue_relationship(
    repository: str,
    issue_number: int,
    pr_number: int,
    pull_body: str | None,
) -> dict | None:
    linked = linked_issue_number(pull_body)
    if linked == str(issue_number):
        return None
    exception = partial_fix_exception(
        repository,
        issue_number,
        pr_number,
        pull_body,
    )
    if exception is not None:
        return {"relationship_exception": exception}
    raise SystemExit(
        f"{repository}#{pr_number}: missing PR-body closing reference "
        f"to #{issue_number}"
    )


def fetch_json(endpoint: str, cache_path: Path):
    if not cache_path.exists():
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            result = subprocess.run(
                [
                    "gh",
                    "api",
                    endpoint,
                    "-H",
                    "Accept: application/vnd.github+json",
                ],
                check=True,
                capture_output=True,
                timeout=JSON_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired as exc:
            raise CollectionError(
                f"gh api timed out after {JSON_TIMEOUT_SECONDS:g}s while collecting "
                "JSON; retry the collection or increase JSON_TIMEOUT_SECONDS"
            ) from exc
        cache_path.write_bytes(result.stdout)
    return json.loads(cache_path.read_text(encoding="utf-8"))


def fetch_archive(owner: str, name: str, base_commit: str) -> Path:
    path = archives.archive_path(CACHE_ROOT, owner, name, base_commit)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary_name = tempfile.mkstemp(
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
        )
        os.close(fd)
        temporary_path = Path(temporary_name)
        try:
            with temporary_path.open("wb") as handle:
                try:
                    subprocess.run(
                        [
                            "gh",
                            "api",
                            f"repos/{owner}/{name}/zipball/{base_commit}",
                        ],
                        check=True,
                        stdout=handle,
                        timeout=ARCHIVE_TIMEOUT_SECONDS,
                    )
                except subprocess.TimeoutExpired as exc:
                    raise CollectionError(
                        f"gh api timed out after {ARCHIVE_TIMEOUT_SECONDS:g}s while "
                        "collecting an archive; retry the collection or increase "
                        "ARCHIVE_TIMEOUT_SECONDS"
                    ) from exc

            if not temporary_path.exists():
                raise CollectionError(
                    "gh api produced no archive output; retry the collection"
                )
            if temporary_path.stat().st_size == 0:
                raise CollectionError(
                    "gh api produced an empty archive; retry the collection"
                )
            temporary_path.replace(path)
        finally:
            temporary_path.unlink(missing_ok=True)
    return path


def main() -> int:
    summary = []
    for repository, labels in CASE_LABELS.items():
        owner, name = repository.split("/")
        api_root = CACHE_ROOT / "api" / f"{owner}__{name}"

        for issue_number in sorted(labels):
            label = labels[issue_number]
            pr_number = label["pull_request"]
            issue = fetch_json(
                f"repos/{repository}/issues/{issue_number}",
                api_root / "issues" / f"{issue_number}.json",
            )
            pull = fetch_json(
                f"repos/{repository}/pulls/{pr_number}",
                api_root / "pulls" / f"{pr_number}.json",
            )
            files = fetch_json(
                f"repos/{repository}/pulls/{pr_number}/files",
                api_root / "files" / f"{pr_number}.json",
            )

            if issue["state"] != "closed":
                raise SystemExit(f"{repository}#{issue_number}: issue is not closed")
            if not pull["merged"]:
                raise SystemExit(f"{repository}#{pr_number}: PR is not merged")
            relationship = validate_issue_relationship(
                repository,
                issue_number,
                pr_number,
                pull.get("body"),
            )

            base_commit = pull["base"]["sha"]
            archive_path = fetch_archive(owner, name, base_commit)
            archive_sha256 = archives.sha256_file(archive_path)
            changed_files = [item["filename"] for item in files]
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

            with tempfile.TemporaryDirectory(prefix="repocompass-collect-") as temporary:
                root = archives.extract_cached_archive(
                    archive_path,
                    Path(temporary),
                    archive_sha256,
                )
                present = sorted(
                    path
                    for path in label["production"]
                    if (root / path).is_file()
                )
            if present != sorted(label["production"]):
                raise SystemExit(
                    f"{repository}#{issue_number}: production files missing at base commit"
                )

            entry = {
                "repository": repository,
                "issue_number": issue_number,
                "pull_request": pr_number,
                "base_commit": base_commit,
                "archive": str(archive_path.relative_to(ROOT)),
                "archive_sha256": archive_sha256,
                "changed_files": changed_files,
            }
            if relationship is not None:
                entry.update(relationship)
            summary.append(entry)

    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
