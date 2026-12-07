import hashlib
from pathlib import Path

import pytest

from benchmark.core import reproducibility
from benchmark.tests.factories import synthetic_dataset, write_dataset


METHOD = {
    "candidate_limit": 3,
    "path_format": "posix-relative-to-repository-root",
    "ground_truth_definition": "merged fix PR changed files with documented issue relationships",
}
DEPENDENCIES = {
    "httpx": "0.28.1",
    "pytest": "9.1.1",
}
DECLARED_REQUIREMENTS = [
    "httpx==0.28.1",
    "pytest>=9.1.1",
]
REQUIREMENT_CASES = [
    pytest.param(
        "httpx==0.28.1\n",
        ["httpx==0.28.1"],
        ["httpx"],
        id="ordinary-pinned",
    ),
    pytest.param(
        'requests>=2.31; python_version >= "3.10"\n',
        ['requests>=2.31; python_version >= "3.10"'],
        ["requests"],
        id="environment-marker",
    ),
    pytest.param(
        "uvloop[extra]==0.19.0\n",
        ["uvloop[extra]==0.19.0"],
        ["uvloop"],
        id="extras",
    ),
    pytest.param(
        "-e .\n",
        ["-e ."],
        [],
        id="editable-local",
    ),
    pytest.param(
        "-e git+https://example.com/pkg.git#egg=editable_pkg\n",
        ["-e git+https://example.com/pkg.git#egg=editable_pkg"],
        ["editable_pkg"],
        id="editable-vcs-egg",
    ),
    pytest.param(
        "git+https://example.com/repo.git@main#egg=vcs_pkg[extra]\n",
        ["git+https://example.com/repo.git@main#egg=vcs_pkg[extra]"],
        ["vcs_pkg"],
        id="vcs-egg",
    ),
    pytest.param(
        r"""demo==1.0 \
    --hash=sha256:abc
""",
        ["demo==1.0 --hash=sha256:abc"],
        ["demo"],
        id="backslash-continuation",
    ),
    pytest.param(
        "pkg==1.0  # safe comment\n"
        "urlpkg @ https://example.com/pkg.whl#sha256=abc\n",
        ["pkg==1.0", "urlpkg @ https://example.com/pkg.whl#sha256=abc"],
        ["pkg", "urlpkg"],
        id="inline-comments",
    ),
    pytest.param(
        "https://example.com/pkg.whl\n"
        "foo@@bar\n"
        "--index-url https://example.com/simple\n",
        ["https://example.com/pkg.whl", "foo@@bar"],
        [],
        id="unsupported",
    ),
]


def _dataset(tmp_path):
    return write_dataset(
        tmp_path / "dataset.json",
        synthetic_dataset("0" * 64),
    )


def _patch_git(
    monkeypatch,
    *,
    head="a" * 40,
    status="",
    tracked=b"",
    staged=b"",
):
    def fake_text(repo_root, *args):
        if args and args[0] == "rev-parse":
            return f"{head}\n"
        if args and args[0] == "status":
            return status
        if args and args[0] == "ls-files":
            return ""
        return ""

    def fake_bytes(repo_root, *args):
        if args[:2] == ("diff", "--binary"):
            return tracked
        if args[:2] == ("diff", "--cached"):
            return staged
        return b""

    monkeypatch.setattr(reproducibility, "_run_git_text", fake_text)
    monkeypatch.setattr(reproducibility, "_run_git_bytes", fake_bytes)
    monkeypatch.setattr(
        reproducibility,
        "_declared_requirements",
        lambda repo_root: list(DECLARED_REQUIREMENTS),
    )
    monkeypatch.setattr(
        reproducibility,
        "_installed_dependency_versions",
        lambda repo_root: dict(DEPENDENCIES),
    )


def _collect_with_patched_git(
    tmp_path,
    monkeypatch,
    *,
    collect_kwargs=None,
    **kwargs,
):
    _patch_git(monkeypatch, **kwargs)
    return reproducibility.collect(
        _dataset(tmp_path),
        2,
        1,
        repo_root=tmp_path,
        method=METHOD,
        **(collect_kwargs or {}),
    )


def test_collect_records_dataset_hash_benchmark_version_and_commit(tmp_path):
    dataset_path = write_dataset(
        tmp_path / "dataset.json",
        synthetic_dataset("0" * 64),
    )
    pytest_monkeypatch = pytest.MonkeyPatch()
    pytest_monkeypatch.setattr(
        reproducibility,
        "get_engine_git_commit",
        lambda repo_root=None: "a" * 40,
    )
    try:
        metadata = reproducibility.collect(dataset_path, 2, 1)
    finally:
        pytest_monkeypatch.undo()

    assert metadata["benchmark_version"] == "1"
    assert metadata["dataset_version"] == 2
    assert metadata["evaluated_issues"] == 1
    assert metadata["dataset_sha256"] == hashlib.sha256(
        dataset_path.read_bytes()
    ).hexdigest()
    assert metadata["engine_git_commit"] == {
        "status": "available",
        "sha": "a" * 40,
    }


def test_collect_reports_unavailable_git_metadata(tmp_path):
    dataset_path = write_dataset(
        tmp_path / "dataset.json",
        synthetic_dataset("0" * 64),
    )
    pytest_monkeypatch = pytest.MonkeyPatch()
    pytest_monkeypatch.setattr(
        reproducibility,
        "get_engine_git_commit",
        lambda repo_root=None: None,
    )
    try:
        metadata = reproducibility.collect(dataset_path, 2, 0)
    finally:
        pytest_monkeypatch.undo()

    assert metadata["evaluated_issues"] == 0
    assert metadata["engine_git_commit"]["status"] == "unavailable"
    assert metadata["engine_git_commit"]["sha"] is None
    assert metadata["engine_git_commit"]["reason"]


def test_get_engine_git_commit_returns_none_when_git_is_unavailable(tmp_path):
    pytest_monkeypatch = pytest.MonkeyPatch()

    def fail(*args, **kwargs):
        raise OSError("git missing")

    pytest_monkeypatch.setattr(reproducibility.subprocess, "run", fail)
    try:
        assert reproducibility.get_engine_git_commit(tmp_path) is None
    finally:
        pytest_monkeypatch.undo()


def test_provenance_reports_clean_worktree(tmp_path, monkeypatch):
    metadata = _collect_with_patched_git(tmp_path, monkeypatch)
    worktree = metadata["provenance"]["git"]["worktree"]

    assert worktree["state"] == "clean"
    assert worktree["has_staged_changes"] is False
    assert worktree["has_modified_tracked_files"] is False
    assert worktree["has_relevant_untracked_files"] is False
    assert worktree["relevant_untracked_files"] == []
    assert worktree["tracked_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    assert worktree["staged_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    assert metadata["provenance"]["status"] == "complete"


def test_provenance_reports_modified_tracked_source(tmp_path, monkeypatch):
    metadata = _collect_with_patched_git(
        tmp_path,
        monkeypatch,
        status=" M engine/issue_mapping.py\n",
        tracked=b"modified tracked diff\n",
    )
    worktree = metadata["provenance"]["git"]["worktree"]

    assert worktree["state"] == "modified_tracked"
    assert worktree["has_modified_tracked_files"] is True
    assert worktree["has_staged_changes"] is False
    assert worktree["tracked_diff_sha256"] == hashlib.sha256(
        b"modified tracked diff\n"
    ).hexdigest()


def test_provenance_reports_staged_changes(tmp_path, monkeypatch):
    metadata = _collect_with_patched_git(
        tmp_path,
        monkeypatch,
        status="M  engine/issue_mapping.py\n",
        staged=b"staged diff\n",
    )
    worktree = metadata["provenance"]["git"]["worktree"]

    assert worktree["state"] == "staged"
    assert worktree["has_staged_changes"] is True
    assert worktree["has_modified_tracked_files"] is False
    assert worktree["staged_diff_sha256"] == hashlib.sha256(
        b"staged diff\n"
    ).hexdigest()


def test_provenance_reports_relevant_untracked_source(tmp_path, monkeypatch):
    metadata = _collect_with_patched_git(
        tmp_path,
        monkeypatch,
        status="?? engine/new_rule.py\n?? benchmark/data/dataset.json\n",
    )
    worktree = metadata["provenance"]["git"]["worktree"]

    assert worktree["state"] == "untracked_source"
    assert worktree["relevant_untracked_files"] == ["engine/new_rule.py"]
    assert worktree["has_relevant_untracked_files"] is True
    assert "benchmark/data/dataset.json" not in str(worktree)


def test_provenance_reports_mixed_state(tmp_path, monkeypatch):
    metadata = _collect_with_patched_git(
        tmp_path,
        monkeypatch,
        status=(
            "M  engine/issue_mapping.py\n"
            " M benchmark/core/report.py\n"
            "?? engine/new_rule.py\n"
        ),
        tracked=b"tracked\n",
        staged=b"staged\n",
    )
    worktree = metadata["provenance"]["git"]["worktree"]

    assert worktree["state"] == "mixed"
    assert worktree["has_staged_changes"] is True
    assert worktree["has_modified_tracked_files"] is True
    assert worktree["relevant_untracked_files"] == ["engine/new_rule.py"]


def test_provenance_reports_unavailable_git_fields_explicitly(tmp_path, monkeypatch):
    monkeypatch.setattr(
        reproducibility,
        "_run_git_text",
        lambda repo_root, *args: None,
    )
    monkeypatch.setattr(
        reproducibility,
        "_run_git_bytes",
        lambda repo_root, *args: None,
    )
    monkeypatch.setattr(
        reproducibility,
        "_declared_requirements",
        lambda repo_root: list(DECLARED_REQUIREMENTS),
    )
    monkeypatch.setattr(
        reproducibility,
        "_installed_dependency_versions",
        lambda repo_root: dict(DEPENDENCIES),
    )

    metadata = reproducibility.collect(
        _dataset(tmp_path),
        2,
        1,
        repo_root=tmp_path,
        method=METHOD,
    )
    provenance = metadata["provenance"]
    worktree = provenance["git"]["worktree"]

    assert provenance["status"] == "partial"
    assert provenance["git"]["head"] is None
    assert worktree["state"] == "unknown"
    assert worktree["tracked_diff_sha256"] is None
    assert worktree["staged_diff_sha256"] is None
    assert worktree["relevant_untracked_files"] is None


def test_declared_requirements_and_installed_dependency_versions_are_distinct(
    tmp_path,
    monkeypatch,
):
    (tmp_path / "requirements.txt").write_text(
        "# runtime\nhttpx==0.28.1\n-r requirements-dev.txt\n\n",
        encoding="utf-8",
    )
    (tmp_path / "requirements-dev.txt").write_text(
        "pytest>=9.1.1\n",
        encoding="utf-8",
    )
    installed = {
        "httpx": "9.9.9",
        "pytest": "9.1.1",
    }
    monkeypatch.setattr(
        reproducibility.importlib.metadata,
        "version",
        lambda name: installed[name],
    )

    assert reproducibility._declared_requirements(tmp_path) == DECLARED_REQUIREMENTS
    assert reproducibility._declared_dependency_names(tmp_path) == [
        "httpx",
        "pytest",
    ]
    assert reproducibility._installed_dependency_versions(tmp_path) == installed


@pytest.mark.parametrize("source, raw, names", REQUIREMENT_CASES)
def test_declared_requirement_cases(tmp_path, source, raw, names):
    (tmp_path / "requirements.txt").write_text(source, encoding="utf-8")
    (tmp_path / "requirements-dev.txt").write_text("", encoding="utf-8")

    assert reproducibility._declared_requirements(tmp_path) == raw
    assert reproducibility._declared_dependency_names(tmp_path) == names


def test_collect_records_dependency_provenance_and_legacy_alias(
    tmp_path,
    monkeypatch,
):
    metadata = _collect_with_patched_git(tmp_path, monkeypatch)
    provenance = metadata["provenance"]
    environment = provenance["environment"]

    assert provenance["schema_version"] == 2
    assert environment["declared_requirements"] == DECLARED_REQUIREMENTS
    assert environment["installed_dependencies"] == DEPENDENCIES
    assert (
        environment["declared_dependencies"]
        == environment["installed_dependencies"]
    )


def test_collect_accepts_deprecated_dependency_versions_alias(
    tmp_path,
    monkeypatch,
):
    alias = {"httpx": "1.2.3"}
    metadata = _collect_with_patched_git(
        tmp_path,
        monkeypatch,
        collect_kwargs={"dependency_versions": dict(alias)},
    )
    environment = metadata["provenance"]["environment"]

    assert environment["installed_dependencies"] == alias
    assert environment["declared_dependencies"] == alias


def test_collect_rejects_conflicting_dependency_keywords(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="dependency_versions"):
        _collect_with_patched_git(
            tmp_path,
            monkeypatch,
            collect_kwargs={
                "installed_dependencies": dict(DEPENDENCIES),
                "dependency_versions": {"httpx": "1.2.3"},
            },
        )


def test_source_manifest_is_deterministic_and_excludes_private_paths(tmp_path):
    engine_dir = tmp_path / "engine"
    engine_dir.mkdir()
    (engine_dir / "sample.py").write_text("value = 1\n", encoding="utf-8")

    private_dirs = (
        tmp_path / "benchmark" / "data",
        tmp_path / "benchmark" / "cache",
        tmp_path / "debug_repos",
    )
    for directory in private_dirs:
        directory.mkdir(parents=True)
    (private_dirs[0] / "dataset.json").write_text("{}", encoding="utf-8")
    (private_dirs[1] / "record.json").write_text("{}", encoding="utf-8")
    (private_dirs[2] / "source.py").write_text("pass\n", encoding="utf-8")

    first_hash, first_files = reproducibility._build_source_manifest(tmp_path)
    second_hash, second_files = reproducibility._build_source_manifest(tmp_path)

    assert first_hash == second_hash
    assert first_files == second_files
    assert [entry["path"] for entry in first_files] == ["engine/sample.py"]
    assert first_hash != hashlib.sha256(b"").hexdigest()


def test_source_manifest_filesystem_discovers_nested_sources_and_tracks_changes(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(
        reproducibility,
        "_run_git_text",
        lambda repo_root, *args: "" if args and args[0] == "ls-files" else None,
    )

    nested_paths = (
        tmp_path / "engine" / "parsers" / "example.py",
        tmp_path / "benchmark" / "core" / "nested" / "helper.py",
        tmp_path / "benchmark" / "tools" / "legacy" / "helper.py",
    )
    for path in nested_paths:
        path.parent.mkdir(parents=True)
        path.write_text("value = 1\n", encoding="utf-8")

    private_paths = (
        tmp_path / "benchmark" / "data" / "dataset.json",
        tmp_path / "benchmark" / "cache" / "api" / "record.json",
        tmp_path / "debug_repos" / "example" / "source.py",
    )
    for path in private_paths:
        path.parent.mkdir(parents=True)
        path.write_text("private = true\n", encoding="utf-8")

    first_hash, first_files = reproducibility._build_source_manifest(tmp_path)
    first_paths = [entry["path"] for entry in first_files]

    for relative in (
        "engine/parsers/example.py",
        "benchmark/core/nested/helper.py",
        "benchmark/tools/legacy/helper.py",
    ):
        assert relative in first_paths

    for path in first_paths:
        assert not Path(path).is_absolute()
        assert "private" not in path
    assert first_paths == sorted(first_paths)
    assert not ({"benchmark/data/dataset.json", "benchmark/cache/api/record.json", "debug_repos/example/source.py"} & set(first_paths))

    nested_paths[0].write_text("value = 2\n", encoding="utf-8")
    second_hash, second_files = reproducibility._build_source_manifest(tmp_path)

    assert second_hash != first_hash
    assert [entry["path"] for entry in second_files] == first_paths
    assert all("private = true" not in str(entry) for entry in second_files)


def test_source_manifest_git_discovery_includes_nested_sources(tmp_path, monkeypatch):
    observed_args = []

    def fake_text(repo_root, *args):
        observed_args.append(args)
        if args and args[0] == "ls-files":
            return (
                "engine/parsers/example.py\n"
                "benchmark/core/nested/helper.py\n"
                "benchmark/tools/legacy/helper.py\n"
                "benchmark/data/dataset.json\n"
            )
        return ""

    monkeypatch.setattr(reproducibility, "_run_git_text", fake_text)

    paths = reproducibility._source_paths_from_git(tmp_path)

    assert "engine/parsers/example.py" in paths
    assert "benchmark/core/nested/helper.py" in paths
    assert "benchmark/tools/legacy/helper.py" in paths
    assert "benchmark/data/dataset.json" not in paths
    assert any("engine/**/*.py" in args for args in observed_args)
    assert any("benchmark/core/**/*.py" in args for args in observed_args)
    assert any("benchmark/tools/**/*.py" in args for args in observed_args)


def test_configuration_hash_is_stable_and_order_independent():
    first = {
        "candidate_limit": 3,
        "path_format": "posix-relative-to-repository-root",
        "ground_truth_definition": "definition",
    }
    reordered = {
        "ground_truth_definition": "definition",
        "candidate_limit": 3,
        "path_format": "posix-relative-to-repository-root",
    }
    changed = dict(first, candidate_limit=5)

    assert reproducibility._configuration_sha256(first) == (
        reproducibility._configuration_sha256(reordered)
    )
    assert reproducibility._configuration_sha256(first) != (
        reproducibility._configuration_sha256(changed)
    )
