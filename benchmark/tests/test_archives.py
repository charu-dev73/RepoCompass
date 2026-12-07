import pytest
from engine.fetch import UnsafeArchiveError

from benchmark.core.archives import (
    ArchiveIntegrityError,
    archive_key,
    archive_path,
    extract_cached_archive,
    sha256_file,
    verify_archive,
)
from benchmark.tests.factories import (
    ARCHIVE_ROOT,
    BASE_COMMIT,
    write_synthetic_archive,
    write_zip,
)


def test_archive_key_is_deterministic_and_commit_specific():
    key = archive_key("example-owner", "example-app", BASE_COMMIT)

    assert key == f"example-owner__example-app__{BASE_COMMIT}"
    assert key == archive_key("Example-Owner", "Example-App", BASE_COMMIT)
    assert key != archive_key("example-owner", "example-app", "2" * 40)


def test_archive_key_rejects_invalid_identity():
    with pytest.raises(ValueError):
        archive_key("bad owner", "example-app", BASE_COMMIT)

    with pytest.raises(ValueError):
        archive_key("example-owner", "example-app", "short")


def test_archive_path_uses_cache_directory(tmp_path):
    path = archive_path(
        tmp_path / "cache",
        "example-owner",
        "example-app",
        BASE_COMMIT,
    )

    assert path.parent.name == "archives"
    assert path.name == f"example-owner__example-app__{BASE_COMMIT}.zip"


def test_sha256_verification(tmp_path):
    path = tmp_path / "archive.zip"
    expected = write_synthetic_archive(path)

    assert sha256_file(path) == expected
    assert verify_archive(path, expected) == expected


def test_sha256_verification_rejects_mismatch(tmp_path):
    path = tmp_path / "archive.zip"
    write_synthetic_archive(path)

    with pytest.raises(ArchiveIntegrityError):
        verify_archive(path, "0" * 64)


def test_extract_cached_archive_uses_existing_safe_extractor(tmp_path):
    zip_path = tmp_path / "archive.zip"
    expected = write_synthetic_archive(zip_path)

    root = extract_cached_archive(
        zip_path,
        tmp_path / "work",
        expected,
    )

    assert root == tmp_path / "work" / "extracted" / ARCHIVE_ROOT
    assert (root / "src" / "app.py").is_file()
    assert (root / "docs" / "app.rst").is_file()


def test_extract_cached_archive_rejects_unsafe_archive(tmp_path):
    zip_path = write_zip(
        tmp_path / "unsafe.zip",
        {"unsafe-root/../evil.py": "pass\n"},
    )
    expected = sha256_file(zip_path)

    with pytest.raises(UnsafeArchiveError):
        extract_cached_archive(
            zip_path,
            tmp_path / "work",
            expected,
        )
