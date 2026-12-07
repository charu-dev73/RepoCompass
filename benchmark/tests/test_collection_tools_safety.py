import subprocess
from pathlib import Path

import pytest

from benchmark.core import archives
from benchmark.tools import collect_benchmark_cases, collect_psf_requests_cases


BASE_COMMIT = "1" * 40
COLLECTORS = (
    pytest.param(
        collect_benchmark_cases,
        {"owner": "owner", "name": "repo"},
        id="benchmark-cases",
    ),
    pytest.param(collect_psf_requests_cases, {}, id="psf-requests"),
)


def _archive_target(module, cache_root, archive_kwargs):
    owner = archive_kwargs.get("owner", "psf")
    name = archive_kwargs.get("name", "requests")
    return archives.archive_path(cache_root, owner, name, BASE_COMMIT)


def _fetch_archive(module, archive_kwargs):
    return module.fetch_archive(base_commit=BASE_COMMIT, **archive_kwargs)


def _temporary_files(final_path):
    return [
        path
        for path in final_path.parent.iterdir()
        if path.name.startswith(f".{final_path.name}.")
        and path.name.endswith(".tmp")
    ]


def _force_download(monkeypatch, target):
    original_exists = Path.exists

    def forced_exists(self):
        if self == target:
            return False
        return original_exists(self)

    monkeypatch.setattr(Path, "exists", forced_exists)


def _success_run(payload, expected_timeout):
    def fake_run(command, **kwargs):
        assert kwargs["check"] is True
        assert kwargs["timeout"] == expected_timeout
        kwargs["stdout"].write(payload)
        return subprocess.CompletedProcess(command, 0)

    return fake_run


def _partial_failure_run(payload, expected_timeout):
    def fake_run(command, **kwargs):
        assert kwargs["check"] is True
        assert kwargs["timeout"] == expected_timeout
        kwargs["stdout"].write(payload)
        raise subprocess.CalledProcessError(1, command)

    return fake_run


def _timeout_run(payload, expected_timeout):
    def fake_run(command, **kwargs):
        assert kwargs["check"] is True
        assert kwargs["timeout"] == expected_timeout
        kwargs["stdout"].write(payload)
        raise subprocess.TimeoutExpired(
            command,
            expected_timeout,
            output=b"secret-output",
            stderr=b"secret-error",
        )

    return fake_run


@pytest.mark.parametrize(("module", "archive_kwargs"), COLLECTORS)
def test_fetch_archive_success_writes_final_file_and_cleans_temp(
    tmp_path,
    monkeypatch,
    module,
    archive_kwargs,
):
    timeout = 17.0
    cache_root = tmp_path / "cache"
    monkeypatch.setattr(module, "CACHE_ROOT", cache_root)
    monkeypatch.setattr(module, "ARCHIVE_TIMEOUT_SECONDS", timeout)
    target = _archive_target(module, cache_root, archive_kwargs)
    monkeypatch.setattr(
        module.subprocess,
        "run",
        _success_run(b"archive-bytes", timeout),
    )

    result = _fetch_archive(module, archive_kwargs)

    assert result == target
    assert target.read_bytes() == b"archive-bytes"
    assert _temporary_files(target) == []


@pytest.mark.parametrize(("module", "archive_kwargs"), COLLECTORS)
def test_fetch_archive_failure_leaves_no_partial_final_file(
    tmp_path,
    monkeypatch,
    module,
    archive_kwargs,
):
    timeout = 13.0
    cache_root = tmp_path / "cache"
    monkeypatch.setattr(module, "CACHE_ROOT", cache_root)
    monkeypatch.setattr(module, "ARCHIVE_TIMEOUT_SECONDS", timeout)
    target = _archive_target(module, cache_root, archive_kwargs)
    monkeypatch.setattr(
        module.subprocess,
        "run",
        _partial_failure_run(b"partial-archive", timeout),
    )

    with pytest.raises(subprocess.CalledProcessError):
        _fetch_archive(module, archive_kwargs)

    assert not target.exists()
    assert _temporary_files(target) == []


@pytest.mark.parametrize(("module", "archive_kwargs"), COLLECTORS)
def test_fetch_archive_failure_preserves_existing_cache(
    tmp_path,
    monkeypatch,
    module,
    archive_kwargs,
):
    timeout = 11.0
    cache_root = tmp_path / "cache"
    monkeypatch.setattr(module, "CACHE_ROOT", cache_root)
    monkeypatch.setattr(module, "ARCHIVE_TIMEOUT_SECONDS", timeout)
    target = _archive_target(module, cache_root, archive_kwargs)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"valid-archive")
    _force_download(monkeypatch, target)
    monkeypatch.setattr(
        module.subprocess,
        "run",
        _partial_failure_run(b"partial-archive", timeout),
    )

    with pytest.raises(subprocess.CalledProcessError):
        _fetch_archive(module, archive_kwargs)

    assert target.read_bytes() == b"valid-archive"
    assert _temporary_files(target) == []


@pytest.mark.parametrize(("module", "archive_kwargs"), COLLECTORS)
def test_fetch_archive_replacement_failure_preserves_existing_cache(
    tmp_path,
    monkeypatch,
    module,
    archive_kwargs,
):
    timeout = 9.0
    cache_root = tmp_path / "cache"
    monkeypatch.setattr(module, "CACHE_ROOT", cache_root)
    monkeypatch.setattr(module, "ARCHIVE_TIMEOUT_SECONDS", timeout)
    target = _archive_target(module, cache_root, archive_kwargs)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"valid-archive")
    _force_download(monkeypatch, target)

    def fail_replace(self, destination):
        raise OSError("replace failed")

    monkeypatch.setattr(Path, "replace", fail_replace)
    monkeypatch.setattr(
        module.subprocess,
        "run",
        _success_run(b"replacement-archive", timeout),
    )

    with pytest.raises(OSError, match="replace failed"):
        _fetch_archive(module, archive_kwargs)

    assert target.read_bytes() == b"valid-archive"
    assert _temporary_files(target) == []


@pytest.mark.parametrize(("module", "archive_kwargs"), COLLECTORS)
def test_fetch_archive_timeout_is_controlled_and_cleans_temp(
    tmp_path,
    monkeypatch,
    module,
    archive_kwargs,
):
    timeout = 3.5
    cache_root = tmp_path / "cache"
    monkeypatch.setattr(module, "CACHE_ROOT", cache_root)
    monkeypatch.setattr(module, "ARCHIVE_TIMEOUT_SECONDS", timeout)
    target = _archive_target(module, cache_root, archive_kwargs)
    monkeypatch.setattr(
        module.subprocess,
        "run",
        _timeout_run(b"partial-archive", timeout),
    )

    with pytest.raises(module.CollectionError) as error:
        _fetch_archive(module, archive_kwargs)

    message = str(error.value)
    assert "timed out" in message
    assert "secret-output" not in message
    assert "secret-error" not in message
    assert not target.exists()
    assert _temporary_files(target) == []


@pytest.mark.parametrize(("module", "archive_kwargs"), COLLECTORS)
def test_fetch_archive_missing_output_is_rejected(
    tmp_path,
    monkeypatch,
    module,
    archive_kwargs,
):
    timeout = 5.0
    cache_root = tmp_path / "cache"
    monkeypatch.setattr(module, "CACHE_ROOT", cache_root)
    monkeypatch.setattr(module, "ARCHIVE_TIMEOUT_SECONDS", timeout)
    target = _archive_target(module, cache_root, archive_kwargs)

    def remove_output(command, **kwargs):
        assert kwargs["timeout"] == timeout
        handle = kwargs["stdout"]
        handle.write(b"partial-archive")
        handle.close()
        Path(handle.name).unlink()
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(module.subprocess, "run", remove_output)

    with pytest.raises(module.CollectionError, match="no archive output"):
        _fetch_archive(module, archive_kwargs)

    assert not target.exists()
    assert _temporary_files(target) == []


@pytest.mark.parametrize(("module", "archive_kwargs"), COLLECTORS)
def test_fetch_archive_empty_output_is_rejected(
    tmp_path,
    monkeypatch,
    module,
    archive_kwargs,
):
    timeout = 4.0
    cache_root = tmp_path / "cache"
    monkeypatch.setattr(module, "CACHE_ROOT", cache_root)
    monkeypatch.setattr(module, "ARCHIVE_TIMEOUT_SECONDS", timeout)
    target = _archive_target(module, cache_root, archive_kwargs)
    monkeypatch.setattr(
        module.subprocess,
        "run",
        _success_run(b"", timeout),
    )

    with pytest.raises(module.CollectionError, match="empty archive"):
        _fetch_archive(module, archive_kwargs)

    assert not target.exists()
    assert _temporary_files(target) == []


@pytest.mark.parametrize("module", (collect_benchmark_cases, collect_psf_requests_cases))
def test_fetch_json_timeout_is_controlled_and_leaves_no_cache(
    tmp_path,
    monkeypatch,
    module,
):
    timeout = 2.5
    cache_path = tmp_path / "cache" / "api" / "item.json"
    monkeypatch.setattr(module, "JSON_TIMEOUT_SECONDS", timeout)

    def timeout_run(command, **kwargs):
        assert kwargs["check"] is True
        assert kwargs["capture_output"] is True
        assert kwargs["timeout"] == timeout
        raise subprocess.TimeoutExpired(
            command,
            timeout,
            output=b"secret-json-output",
            stderr=b"secret-json-error",
        )

    monkeypatch.setattr(module.subprocess, "run", timeout_run)

    with pytest.raises(module.CollectionError) as error:
        module.fetch_json("endpoint", cache_path)

    message = str(error.value)
    assert "timed out" in message
    assert "secret-json-output" not in message
    assert "secret-json-error" not in message
    assert not cache_path.exists()


@pytest.mark.parametrize("module", (collect_benchmark_cases, collect_psf_requests_cases))
def test_fetch_json_cache_hit_does_not_run_subprocess(tmp_path, monkeypatch, module):
    cache_path = tmp_path / "cache" / "api" / "item.json"
    cache_path.parent.mkdir(parents=True)
    cache_path.write_bytes(b'{"ok": true}')
    calls = []

    def unexpected_run(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("subprocess must not run on a cache hit")

    monkeypatch.setattr(module.subprocess, "run", unexpected_run)

    assert module.fetch_json("endpoint", cache_path) == {"ok": True}
    assert calls == []


@pytest.mark.parametrize(("module", "archive_kwargs"), COLLECTORS)
def test_fetch_archive_cache_hit_does_not_run_subprocess(
    tmp_path,
    monkeypatch,
    module,
    archive_kwargs,
):
    cache_root = tmp_path / "cache"
    monkeypatch.setattr(module, "CACHE_ROOT", cache_root)
    target = _archive_target(module, cache_root, archive_kwargs)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"valid-archive")
    calls = []

    def unexpected_run(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("subprocess must not run on a cache hit")

    monkeypatch.setattr(module.subprocess, "run", unexpected_run)

    assert _fetch_archive(module, archive_kwargs) == target
    assert target.read_bytes() == b"valid-archive"
    assert calls == []
