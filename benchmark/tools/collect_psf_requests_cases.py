from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from benchmark.core import archives

CASES = (
    (6711, 7315),
    (7432, 7433),
    (7375, 7376),
)
CACHE_ROOT = ROOT / "benchmark" / "cache"
JSON_TIMEOUT_SECONDS = 30.0
ARCHIVE_TIMEOUT_SECONDS = 120.0


class CollectionError(RuntimeError):
    """Raised when benchmark collection cannot complete safely."""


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


def fetch_archive(base_commit: str) -> Path:
    path = archives.archive_path(CACHE_ROOT, "psf", "requests", base_commit)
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
                            f"repos/psf/requests/zipball/{base_commit}",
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
    api_root = CACHE_ROOT / "api" / "psf_requests"

    for issue_number, pr_number in CASES:
        issue = fetch_json(
            f"repos/psf/requests/issues/{issue_number}",
            api_root / "issues" / f"{issue_number}.json",
        )
        pull = fetch_json(
            f"repos/psf/requests/pulls/{pr_number}",
            api_root / "pulls" / f"{pr_number}.json",
        )
        files = fetch_json(
            f"repos/psf/requests/pulls/{pr_number}/files",
            api_root / "files" / f"{pr_number}.json",
        )
        base_commit = pull["base"]["sha"]
        archive_path = fetch_archive(base_commit)
        archive_sha256 = archives.sha256_file(archive_path)

        with tempfile.TemporaryDirectory(prefix="repocompass-collect-") as temp:
            root = archives.extract_cached_archive(
                archive_path,
                Path(temp),
                archive_sha256,
            )
            present_files = sorted(
                item["filename"]
                for item in files
                if (root / item["filename"]).is_file()
            )

        summary.append({
            "issue_number": issue_number,
            "issue_title": issue["title"],
            "pr_number": pr_number,
            "pr_title": pull["title"],
            "base_commit": base_commit,
            "archive": str(archive_path.relative_to(ROOT)),
            "archive_sha256": archive_sha256,
            "changed_files": [item["filename"] for item in files],
            "changed_files_present_at_base": present_files,
        })

    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
