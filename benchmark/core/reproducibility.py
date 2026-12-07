from __future__ import annotations

import fnmatch
import hashlib
import importlib.metadata
import json
import platform
import re
import subprocess
from pathlib import Path, PurePosixPath
from typing import Any

from benchmark.core.archives import sha256_file

BENCHMARK_VERSION = "1"
PROVENANCE_SCHEMA_VERSION = 2
_DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[2]
_SHA_PATTERN = re.compile(r"^[0-9a-f]{40}$")
_DRIVE_PATTERN = re.compile(r"^[A-Za-z]:")
_REQUIREMENT_NAME_PATTERN = re.compile(
    r"^([A-Za-z0-9][A-Za-z0-9._-]*)"
    r"(?:"
    r"(?=\[|===|==|!=|<=|>=|~=|<|>|;|$)"
    r"|(?=\s+(?:@|\[|===|==|!=|<=|>=|~=|<|>|;))"
    r")"
)
_EDITABLE_REQUIREMENT_PATTERN = re.compile(
    r"^(?:-e|--editable)(?:\s+|=)(.+)$"
)
_VCS_REQUIREMENT_PATTERN = re.compile(
    r"^(?:git|hg|svn|bzr)\+",
    re.IGNORECASE,
)
_EGG_NAME_PATTERN = re.compile(
    r"[#&]egg=([A-Za-z0-9][A-Za-z0-9._-]*)"
)

_SOURCE_ALLOWLIST = (
    "api.py",
    "cli.py",
    "pytest.ini",
    "requirements.txt",
    "requirements-dev.txt",
    "engine/*.py",
    "engine/**/*.py",
    "benchmark/run.py",
    "benchmark/core/*.py",
    "benchmark/core/**/*.py",
    "benchmark/tools/*.py",
    "benchmark/tools/**/*.py",
)
_REQUIREMENT_FILES = ("requirements.txt", "requirements-dev.txt")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_text(data: str) -> str:
    return _sha256_bytes(data.encode("utf-8"))


def _run_git_text(repo_root: Path, *args: str) -> str | None:
    root = Path(repo_root) if repo_root is not None else _DEFAULT_REPO_ROOT
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=str(root),
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout


def _run_git_bytes(repo_root: Path, *args: str) -> bytes | None:
    root = Path(repo_root) if repo_root is not None else _DEFAULT_REPO_ROOT
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=str(root),
            capture_output=True,
            check=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout


def get_engine_git_commit(repo_root: Path | None = None) -> str | None:
    root = Path(repo_root) if repo_root is not None else _DEFAULT_REPO_ROOT
    output = _run_git_text(root, "rev-parse", "HEAD")
    if output is None:
        return None

    commit = output.strip()
    if not _SHA_PATTERN.fullmatch(commit):
        return None
    return commit


def _normalize_source_path(value: str) -> str | None:
    path = value.strip().replace("\\", "/")
    if not path or path.startswith("/") or _DRIVE_PATTERN.match(path):
        return None

    parts = PurePosixPath(path).parts
    if not parts or any(part == ".." for part in parts):
        return None
    return PurePosixPath(*parts).as_posix()


def _is_allowed_source_path(path: str | None) -> bool:
    if path is None:
        return False
    return any(
        fnmatch.fnmatchcase(path, pattern)
        for pattern in _SOURCE_ALLOWLIST
    )


def _source_paths_from_filesystem(repo_root: Path) -> set[str]:
    paths: set[str] = set()
    for pattern in _SOURCE_ALLOWLIST:
        for candidate in repo_root.glob(pattern):
            if candidate.is_symlink() or not candidate.is_file():
                continue
            relative = _normalize_source_path(
                candidate.relative_to(repo_root).as_posix()
            )
            if _is_allowed_source_path(relative):
                paths.add(relative)
    return paths


def _source_paths_from_git(repo_root: Path) -> set[str]:
    output = _run_git_text(repo_root, "ls-files", "--", *_SOURCE_ALLOWLIST)
    if output is None:
        return set()

    paths: set[str] = set()
    for line in output.splitlines():
        relative = _normalize_source_path(line)
        if _is_allowed_source_path(relative):
            paths.add(relative)
    return paths


def _source_file_sha256(repo_root: Path, relative_path: str) -> str | None:
    path = repo_root / relative_path
    if path.is_symlink() or not path.is_file():
        return None
    return sha256_file(path)


def _build_source_manifest(
    repo_root: Path,
    extra_paths: tuple[str, ...] = (),
) -> tuple[str, list[dict[str, Any]]]:
    paths = _source_paths_from_filesystem(repo_root)
    paths.update(_source_paths_from_git(repo_root))
    for path in extra_paths:
        if _is_allowed_source_path(path):
            paths.add(path)

    entries: list[dict[str, Any]] = []
    digest_parts: list[str] = []
    for relative_path in sorted(paths):
        file_hash = _source_file_sha256(repo_root, relative_path)
        entries.append({"path": relative_path, "sha256": file_hash})
        digest_parts.append(
            f"{relative_path}\0{file_hash or '<missing>'}\n",
        )

    return _sha256_text("".join(digest_parts)), entries


def _status_entries(repo_root: Path) -> list[dict[str, str]] | None:
    output = _run_git_text(
        repo_root,
        "status",
        "--porcelain=v1",
        "--untracked-files=all",
    )
    if output is None:
        return None

    entries: list[dict[str, str]] = []
    for line in output.splitlines():
        if len(line) < 4:
            continue
        status = line[:2]
        path_value = line[3:]
        if " -> " in path_value:
            path_value = path_value.split(" -> ")[-1]
        relative = _normalize_source_path(path_value)
        if relative is not None:
            entries.append({"status": status, "path": relative})
    return entries


def _worktree_state(repo_root: Path) -> dict[str, Any]:
    entries = _status_entries(repo_root)
    tracked_diff = _run_git_bytes(repo_root, "diff", "--binary")
    staged_diff = _run_git_bytes(repo_root, "diff", "--cached", "--binary")

    available = entries is not None and tracked_diff is not None and staged_diff is not None
    if entries is None:
        entries = []

    has_staged = any(entry["status"][0] not in (" ", "?") for entry in entries)
    has_modified = any(entry["status"][1] not in (" ", "?") for entry in entries)
    untracked_files = [
        entry["path"]
        for entry in entries
        if entry["status"] == "??" and _is_allowed_source_path(entry["path"])
    ]

    if not available:
        state = "unknown"
    elif not has_staged and not has_modified and not untracked_files:
        state = "clean"
    elif not has_staged and not has_modified and untracked_files:
        state = "untracked_source"
    elif not has_staged and has_modified and not untracked_files:
        state = "modified_tracked"
    elif has_staged and not has_modified and not untracked_files:
        state = "staged"
    else:
        state = "mixed"

    return {
        "state": state,
        "has_staged_changes": has_staged if available else None,
        "has_modified_tracked_files": has_modified if available else None,
        "has_relevant_untracked_files": bool(untracked_files) if available else None,
        "relevant_untracked_files": untracked_files if available else None,
        "tracked_diff_sha256": (
            _sha256_bytes(tracked_diff) if tracked_diff is not None else None
        ),
        "staged_diff_sha256": (
            _sha256_bytes(staged_diff) if staged_diff is not None else None
        ),
    }


def _configuration_sha256(method: dict[str, Any] | None) -> str | None:
    if method is None:
        return None
    canonical = json.dumps(
        method,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return _sha256_text(canonical)


def _strip_inline_comment(line: str) -> str:
    """Remove a safe trailing comment from a requirement line."""
    for index, char in enumerate(line):
        if char == "#" and (index == 0 or line[index - 1].isspace()):
            return line[:index].rstrip()
    return line.rstrip()


def _logical_requirement_lines(path: Path) -> list[str]:
    """Return logical declarations with backslash continuations joined."""
    logical: list[str] = []
    current: str | None = None

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = _strip_inline_comment(raw_line.strip())

        if current is not None:
            if not line:
                continue
            if line.endswith("\\"):
                current = (
                    current.rstrip("\\").rstrip()
                    + " "
                    + line[:-1].strip()
                ).strip()
            else:
                logical.append((current + " " + line).strip())
                current = None
            continue

        if not line:
            continue

        if line.endswith("\\"):
            current = line[:-1].strip()
            continue

        logical.append(line)

    if current is not None:
        logical.append(current.rstrip("\\").strip())

    return logical


def _declared_requirements(repo_root: Path) -> list[str]:
    """Return raw logical declarations, not validated PEP 508 requirements."""
    requirements: list[str] = []
    for filename in _REQUIREMENT_FILES:
        path = repo_root / filename
        if path.is_symlink() or not path.is_file():
            continue
        for declaration in _logical_requirement_lines(path):
            if declaration.startswith("#"):
                continue
            if (
                declaration.startswith("-")
                and _EDITABLE_REQUIREMENT_PATTERN.match(declaration) is None
            ):
                continue
            requirements.append(declaration)
    return requirements


def _dependency_name_from_declaration(declaration: str) -> str | None:
    """Extract a reliable package name from a raw declaration when possible."""
    text = declaration.strip()
    editable = _EDITABLE_REQUIREMENT_PATTERN.match(text)
    if editable is not None:
        text = editable.group(1).strip()
        if not text:
            return None

    if _VCS_REQUIREMENT_PATTERN.match(text):
        egg = _EGG_NAME_PATTERN.search(text)
        return egg.group(1) if egg is not None else None

    lowered = text.lower()
    if lowered.startswith(("http://", "https://", "-")):
        return None

    match = _REQUIREMENT_NAME_PATTERN.match(text)
    if match is None:
        return None
    return match.group(1)


def _declared_dependency_names(repo_root: Path) -> list[str]:
    """Return sorted package names reliably extracted from declarations."""
    names: set[str] = set()
    for declaration in _declared_requirements(repo_root):
        name = _dependency_name_from_declaration(declaration)
        if name is not None:
            names.add(name)
    return sorted(names)


def _installed_dependency_versions(repo_root: Path) -> dict[str, str | None]:
    """Resolve declared package names against installed distribution metadata."""
    versions: dict[str, str | None] = {}
    for name in _declared_dependency_names(repo_root):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return versions


def collect(
    dataset_path: Path,
    dataset_schema_version: int,
    evaluated_issues: int,
    *,
    repo_root: Path | None = None,
    method: dict[str, Any] | None = None,
    runner: str = "benchmark.run:main",
    installed_dependencies: dict[str, str | None] | None = None,
    dependency_versions: dict[str, str | None] | None = None,
) -> dict[str, Any]:
    """Collect reproducibility metadata.

    ``declared_requirements`` records raw logical requirement declarations.
    ``installed_dependencies`` records versions resolved from installed
    distribution metadata. ``declared_dependencies`` remains a legacy alias
    for installed versions so schema-1 consumers keep working.
    ``dependency_versions`` is a deprecated alias for
    ``installed_dependencies``; supplying both is an error.
    """
    if installed_dependencies is not None and dependency_versions is not None:
        raise ValueError(
            "Pass only one of installed_dependencies or dependency_versions"
        )
    if installed_dependencies is None:
        installed_dependencies = dependency_versions

    root = Path(repo_root) if repo_root is not None else _DEFAULT_REPO_ROOT
    commit = get_engine_git_commit(root)
    dataset_sha256 = sha256_file(Path(dataset_path))
    worktree = _worktree_state(root)
    extra_untracked = tuple(worktree["relevant_untracked_files"] or ())
    manifest_sha256, manifest_files = _build_source_manifest(root, extra_untracked)
    dependencies = (
        installed_dependencies
        if installed_dependencies is not None
        else _installed_dependency_versions(root)
    )
    config_sha256 = _configuration_sha256(method)

    git_metadata: dict[str, Any]
    if commit is None:
        git_metadata = {
            "status": "unavailable",
            "sha": None,
            "reason": "engine Git commit could not be read",
        }
    else:
        git_metadata = {
            "status": "available",
            "sha": commit,
        }

    provenance_complete = (
        commit is not None
        and worktree["state"] != "unknown"
        and manifest_sha256 is not None
        and config_sha256 is not None
    )
    provenance = {
        "schema_version": PROVENANCE_SCHEMA_VERSION,
        "status": "complete" if provenance_complete else "partial",
        "git": {
            "head": commit,
            "head_status": git_metadata["status"],
            "worktree": worktree,
        },
        "source_manifest": {
            "sha256": manifest_sha256,
            "allowlist": list(_SOURCE_ALLOWLIST),
            "files": manifest_files,
        },
        "runner": {
            "entrypoint": runner,
            "configuration_sha256": config_sha256,
        },
        "dataset": {
            "sha256": dataset_sha256,
            "schema_version": dataset_schema_version,
        },
        "environment": {
            "python_version": platform.python_version(),
            "declared_requirements": _declared_requirements(root),
            "installed_dependencies": dependencies,
            "declared_dependencies": dependencies,
        },
    }

    return {
        "benchmark_version": BENCHMARK_VERSION,
        "dataset_version": dataset_schema_version,
        "dataset_sha256": dataset_sha256,
        "engine_git_commit": git_metadata,
        "evaluated_issues": evaluated_issues,
        "provenance": provenance,
    }
