from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from engine.fetch import extract_repo_zip

from benchmark.core import dataset as dataset_module

_NAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")
_SHA_PATTERN = re.compile(r"^[0-9a-f]{40}$")
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class ArchiveIntegrityError(ValueError):
    pass


def archive_key(owner: str, repo: str, base_commit: str) -> str:
    if not _NAME_PATTERN.fullmatch(owner):
        raise ValueError("owner contains invalid characters")
    if not _NAME_PATTERN.fullmatch(repo):
        raise ValueError("repo contains invalid characters")
    if not _SHA_PATTERN.fullmatch(base_commit):
        raise ValueError("base_commit must be 40 lowercase hex characters")
    return dataset_module.archive_identity(owner, repo, base_commit)


def archive_path(
    cache_root: Path,
    owner: str,
    repo: str,
    base_commit: str,
) -> Path:
    return Path(cache_root) / "archives" / f"{archive_key(owner, repo, base_commit)}.zip"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(64 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_archive(path: Path, expected_sha256: str) -> str:
    if not _SHA256_PATTERN.fullmatch(expected_sha256):
        raise ValueError("expected_sha256 must be 64 lowercase hex characters")

    actual_sha256 = sha256_file(path)
    if actual_sha256 != expected_sha256:
        raise ArchiveIntegrityError(
            f"archive SHA-256 mismatch: expected {expected_sha256}, "
            f"got {actual_sha256}"
        )
    return actual_sha256


def extract_cached_archive(
    zip_path: Path,
    workdir: Path,
    expected_sha256: str,
) -> Path:
    verify_archive(zip_path, expected_sha256)
    return extract_repo_zip(
        Path(zip_path),
        Path(workdir) / "extracted",
    )
