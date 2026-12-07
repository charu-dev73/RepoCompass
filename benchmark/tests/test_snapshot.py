import pytest

from benchmark.core.snapshot import (
    SnapshotValidationError,
    validate_snapshot_paths,
)


def test_existing_relative_file_is_accepted(tmp_path):
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "src" / "app.py").write_text("pass\n", encoding="utf-8")

    validate_snapshot_paths(root, ["src/app.py"])


def test_missing_ground_truth_path_is_rejected(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()

    with pytest.raises(SnapshotValidationError, match="missing"):
        validate_snapshot_paths(root, ["src/missing.py"])


def test_path_traversal_is_rejected(tmp_path):
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (tmp_path / "outside.py").write_text("pass\n", encoding="utf-8")

    with pytest.raises(SnapshotValidationError, match="not normalized"):
        validate_snapshot_paths(root, ["../outside.py"])


def test_absolute_path_is_rejected(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()

    with pytest.raises(SnapshotValidationError, match="not normalized"):
        validate_snapshot_paths(root, ["/tmp/app.py"])
