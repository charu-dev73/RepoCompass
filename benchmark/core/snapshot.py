from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import Iterable


class SnapshotValidationError(ValueError):
    pass


def validate_snapshot_paths(root: Path, paths: Iterable[str]) -> None:
    root_resolved = Path(root).resolve()

    for raw_path in paths:
        path = str(raw_path)
        pure_path = PurePosixPath(path)
        invalid = (
            not path
            or "\\" in path
            or pure_path.is_absolute()
            or path in (".", "./")
            or ".." in pure_path.parts
            or "." in pure_path.parts
            or path != pure_path.as_posix()
        )
        if invalid:
            raise SnapshotValidationError(
                "ground-truth path is not normalized and repository-relative: "
                f"{path}"
            )

        candidate = root_resolved.joinpath(*pure_path.parts)
        try:
            resolved = candidate.resolve(strict=True)
        except (OSError, RuntimeError):
            raise SnapshotValidationError(
                "ground-truth path is missing from the base-commit snapshot: "
                f"{path}"
            ) from None

        try:
            resolved.relative_to(root_resolved)
        except ValueError:
            raise SnapshotValidationError(
                f"ground-truth path resolves outside the repository root: {path}"
            ) from None

        if not resolved.is_file():
            raise SnapshotValidationError(
                f"ground-truth path is not a regular file: {path}"
            )
