import builtins
import io
import os
from pathlib import Path

import pytest

from benchmark.tests.no_network import install_no_network_guard


def pytest_addoption(parser):
    parser.addoption(
        "--run-private-data",
        action="store_true",
        default=False,
        help="run benchmark tests marked private_data",
    )


def pytest_collection_modifyitems(config, items):
    if config.getoption("--run-private-data"):
        return

    skip_private = pytest.mark.skip(
        reason="private data test requires --run-private-data",
    )
    for item in items:
        if "private_data" in item.keywords:
            item.add_marker(skip_private)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _private_files() -> tuple[Path, ...]:
    root = _repo_root()
    return (
        root / "benchmark" / "data" / "dataset.json",
        root / "benchmark" / "data" / "exclusions.json",
    )


def _private_directories() -> tuple[Path, ...]:
    root = _repo_root()
    return (
        root / "benchmark" / "cache",
        root / "debug_repos",
    )


def _is_private_path(path: object) -> bool:
    try:
        resolved = Path(os.fsdecode(path)).resolve()
    except (TypeError, ValueError):
        return False

    if any(resolved == candidate for candidate in _private_files()):
        return True

    return any(
        resolved == directory or directory in resolved.parents
        for directory in _private_directories()
    )


def _deny_private_read(path: object) -> None:
    if _is_private_path(path):
        raise AssertionError(
            "public benchmark tests must not read private benchmark data",
        )


def _guard_path_method(original):
    def guarded(self, *args, **kwargs):
        _deny_private_read(self)
        return original(self, *args, **kwargs)

    return guarded


def _guard_open(original):
    def guarded(file, *args, **kwargs):
        _deny_private_read(file)
        return original(file, *args, **kwargs)

    return guarded


def install_private_data_guard(monkeypatch) -> None:
    for name in ("read_text", "read_bytes", "open"):
        monkeypatch.setattr(
            Path,
            name,
            _guard_path_method(getattr(Path, name)),
        )

    for module in (builtins, io):
        monkeypatch.setattr(module, "open", _guard_open(module.open))


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    install_no_network_guard(monkeypatch)


@pytest.fixture(autouse=True)
def no_private_data(monkeypatch, request):
    if request.config.getoption("--run-private-data"):
        yield
        return

    install_private_data_guard(monkeypatch)
    yield
