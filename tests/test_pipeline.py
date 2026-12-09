import zipfile
from pathlib import Path

import pytest

from engine import pipeline
from engine.fetch import (
    GitHubAPIError,
    InvalidGitHubURL,
    RepositoryNotFound,
)
from engine.issues import (
    IssueDiscoveryResult,
    IssueDiscoveryStatus,
)


def make_repo_zip(path):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "pallets-flask-abc123/app.py",
            '"""Application entry."""\n\ndef main():\n    pass\n\n'
            'if __name__ == "__main__":\n    main()\n',
        )
        archive.writestr(
            "pallets-flask-abc123/pkg/util.py",
            "def helper():\n    pass\n",
        )
        archive.writestr("pallets-flask-abc123/README.md", "")
        archive.writestr("pallets-flask-abc123/venv/lib.py", "")


def make_issue_repo_zip(path):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "example-repo-abc123/src/auth.py",
            'def refresh_token():\n'
            '    """Refresh an authentication token."""\n'
            "    pass\n",
        )
        archive.writestr(
            "example-repo-abc123/src/database.py",
            "def connect():\n    pass\n",
        )
        archive.writestr(
            "example-repo-abc123/docs/auth.md",
            "# Authentication\n\n"
            "Token refresh failures can happen when authentication "
            "credentials expire.\n",
        )
        archive.writestr(
            "example-repo-abc123/docs/install.md",
            "# Installation\n\nInstall the package with pip.\n",
        )
        archive.writestr(
            "example-repo-abc123/README.md",
            "# Example\n",
        )


def contribution_issue():
    return {
        "number": 42,
        "title": "Token refresh fails",
        "body": (
            "The `refresh_token` function in `src/auth.py` fails. "
            "Please update the authentication docs."
        ),
        "url": "https://github.com/example/repo/issues/42",
        "labels": ["good first issue"],
    }


def test_load_repository_maps_issue_to_files_and_docs(
    monkeypatch,
    tmp_path,
):
    def fake_download(owner, repo, dest_dir):
        zip_path = dest_dir / "repo.zip"
        make_issue_repo_zip(zip_path)
        return zip_path

    issue = contribution_issue()

    monkeypatch.setattr(pipeline, "download_repo_zip", fake_download)
    monkeypatch.setattr(
        pipeline,
        "discover_contribution_issues",
        lambda owner, repo: IssueDiscoveryResult(issues=[issue]),
    )

    snapshot = pipeline.load_repository(
        "https://github.com/example/repo",
        tmp_path,
        fetch_issues=True,
    )

    assert snapshot.contribution_issues == [issue]
    assert snapshot.issue_discovery["status"] == "complete"
    assert snapshot.issue_discovery["complete"] is True

    file_matches = snapshot.issue_file_matches[42]
    assert file_matches[0]["path"] == "src/auth.py"
    assert file_matches[0]["score"] == 198
    assert "Issue explicitly mentions this file" in file_matches[0]["reasons"]
    assert (
        "Defines the mentioned identifier `refresh_token`"
        in file_matches[0]["reasons"]
    )

    doc_matches = snapshot.issue_doc_matches[42]
    assert doc_matches[0]["path"] == Path("docs/auth.md")
    assert doc_matches[0]["score"] == 42
    assert (
        "Issue title term 'refresh' appears in the document."
        in doc_matches[0]["reasons"]
    )
    assert (
        "Related title phrase 'token refresh' appears in a paragraph."
        in doc_matches[0]["reasons"]
    )


def test_missing_optional_issue_fields_do_not_abort_analysis(
    monkeypatch,
    tmp_path,
):
    def fake_download(owner, repo, dest_dir):
        zip_path = dest_dir / "repo.zip"
        make_issue_repo_zip(zip_path)
        return zip_path

    issue = {
        "number": 7,
        "title": "Authentication token refresh is confusing",
        "url": "https://github.com/example/repo/issues/7",
    }

    monkeypatch.setattr(pipeline, "download_repo_zip", fake_download)
    monkeypatch.setattr(
        pipeline,
        "discover_contribution_issues",
        lambda owner, repo: IssueDiscoveryResult(issues=[issue]),
    )

    snapshot = pipeline.load_repository(
        "https://github.com/example/repo",
        tmp_path,
        fetch_issues=True,
    )

    assert snapshot.contribution_issues == [issue]
    assert snapshot.issue_discovery["status"] == "complete"
    assert snapshot.discovery.python_files == [
        Path("src/auth.py"),
        Path("src/database.py"),
    ]
    assert snapshot.doc_discovery.doc_files == [
        Path("README.md"),
        Path("docs/auth.md"),
        Path("docs/install.md"),
    ]
    assert 7 in snapshot.issue_file_matches
    assert 7 in snapshot.issue_doc_matches


def test_malformed_optional_issue_data_warns_without_aborting(
    monkeypatch,
    tmp_path,
    capsys,
):
    def fake_download(owner, repo, dest_dir):
        zip_path = dest_dir / "repo.zip"
        make_issue_repo_zip(zip_path)
        return zip_path

    def fake_discovery(owner, repo):
        error = GitHubAPIError(
            "Malformed GitHub issue response at index 0: "
            "'labels' must be a list"
        )
        return IssueDiscoveryResult(
            status=IssueDiscoveryStatus.FAILED,
            warnings=[f"could not fetch contribution issues: {error}"],
            error=error,
        )

    monkeypatch.setattr(pipeline, "download_repo_zip", fake_download)
    monkeypatch.setattr(
        pipeline,
        "discover_contribution_issues",
        fake_discovery,
    )

    snapshot = pipeline.load_repository(
        "https://github.com/example/repo",
        tmp_path,
        fetch_issues=True,
    )

    assert snapshot.contribution_issues == []
    assert snapshot.issue_file_matches == {}
    assert snapshot.issue_doc_matches == {}
    assert snapshot.issue_discovery["status"] == "failed"
    assert snapshot.issue_discovery["complete"] is False
    assert snapshot.discovery.python_files == [
        Path("src/auth.py"),
        Path("src/database.py"),
    ]

    captured = capsys.readouterr()

    assert "Warning: could not fetch contribution issues" in captured.err
    assert "'labels' must be a list" in captured.err


def test_load_repository_runs_the_full_chain(monkeypatch, tmp_path):
    def fake_download(owner, repo, dest_dir):
        zip_path = dest_dir / "repo.zip"
        make_repo_zip(zip_path)
        return zip_path

    monkeypatch.setattr(pipeline, "download_repo_zip", fake_download)

    snapshot = pipeline.load_repository(
        "https://github.com/pallets/flask",
        tmp_path,
    )

    assert (snapshot.owner, snapshot.repo) == ("pallets", "flask")
    assert snapshot.discovery.python_files == [
        Path("app.py"),
        Path("pkg/util.py"),
    ]
    assert snapshot.discovery.skipped_dirs == [Path("venv")]

    assert [info.path for info in snapshot.files] == [
        Path("app.py"),
        Path("pkg/util.py"),
    ]

    app_info, util_info = snapshot.files

    assert app_info.docstring == "Application entry."
    assert app_info.functions == ["main"]
    assert app_info.has_main_guard is True
    assert app_info.parse_error is None

    assert util_info.functions == ["helper"]
    assert util_info.has_main_guard is False
    assert util_info.parse_error is None


def test_issue_not_found_warns_without_aborting(
    monkeypatch,
    tmp_path,
    capsys,
):
    def fake_download(owner, repo, dest_dir):
        zip_path = dest_dir / "repo.zip"
        make_repo_zip(zip_path)
        return zip_path

    def fake_discovery(owner, repo):
        error = RepositoryNotFound(
            f"{owner}/{repo} not found, or it is not public"
        )
        return IssueDiscoveryResult(
            status=IssueDiscoveryStatus.FAILED,
            warnings=[f"could not fetch contribution issues: {error}"],
            error=error,
        )

    monkeypatch.setattr(pipeline, "download_repo_zip", fake_download)
    monkeypatch.setattr(
        pipeline,
        "discover_contribution_issues",
        fake_discovery,
    )

    snapshot = pipeline.load_repository(
        "https://github.com/pallets/flask",
        tmp_path,
        fetch_issues=True,
    )

    assert snapshot.contribution_issues == []
    assert snapshot.issue_discovery["status"] == "failed"
    assert snapshot.discovery.python_files == [
        Path("app.py"),
        Path("pkg/util.py"),
    ]

    captured = capsys.readouterr()

    assert "Warning: could not fetch contribution issues" in captured.err
    assert "not found" in captured.err


def test_load_repository_private_repo_rejected(monkeypatch, tmp_path):
    import httpx

    def fake_get(*args, **kwargs):
        return httpx.Response(
            200,
            json={
                "full_name": "example/repo",
                "default_branch": "main",
                "size": 100,
                "language": "Python",
                "private": True,
            },
        )

    monkeypatch.setattr("engine.fetch.httpx.get", fake_get)
    monkeypatch.setattr(
        "engine.fetch.httpx.stream",
        lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("zipball must not be requested")
        ),
    )
    monkeypatch.setattr(
        pipeline,
        "extract_repo_zip",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not extract")),
    )
    monkeypatch.setattr(
        pipeline,
        "discover_contribution_issues",
        lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("should not fetch issues")
        ),
    )

    with pytest.raises(RepositoryNotFound):
        pipeline.load_repository(
            "https://github.com/example/repo", tmp_path, fetch_issues=True
        )


def test_budget_exhausted_issue_scan_keeps_partial_results(
    monkeypatch,
    tmp_path,
    capsys,
):
    def fake_download(owner, repo, dest_dir):
        zip_path = dest_dir / "repo.zip"
        make_issue_repo_zip(zip_path)
        return zip_path

    issue = contribution_issue()
    warning = (
        "contribution issue scan stopped after 300 items because "
        "the scan budget (300) was exhausted"
    )

    monkeypatch.setattr(pipeline, "download_repo_zip", fake_download)
    monkeypatch.setattr(
        pipeline,
        "discover_contribution_issues",
        lambda owner, repo: IssueDiscoveryResult(
            issues=[issue],
            status=IssueDiscoveryStatus.BUDGET_EXHAUSTED,
            scanned_items=300,
            pages_fetched=3,
            warnings=[warning],
        ),
    )

    snapshot = pipeline.load_repository(
        "https://github.com/example/repo",
        tmp_path,
        fetch_issues=True,
    )

    assert snapshot.contribution_issues == [issue]
    assert snapshot.issue_discovery == {
        "status": "budget_exhausted",
        "complete": False,
        "issues_found": 1,
        "scanned_items": 300,
        "pages_fetched": 3,
        "warnings": [warning],
        "error": None,
    }
    assert 42 in snapshot.issue_file_matches
    assert 42 in snapshot.issue_doc_matches
    assert f"Warning: {warning}" in capsys.readouterr().err


def test_load_repository_resolves_symlinked_workdir(
    monkeypatch,
    tmp_path,
):
    real_workdir = tmp_path / "real"
    real_workdir.mkdir()
    linked_workdir = tmp_path / "linked"
    linked_workdir.symlink_to(
        real_workdir,
        target_is_directory=True,
    )

    def fake_download(owner, repo, dest_dir):
        assert dest_dir == real_workdir
        zip_path = dest_dir / "repo.zip"
        make_repo_zip(zip_path)
        return zip_path

    monkeypatch.setattr(pipeline, "download_repo_zip", fake_download)

    snapshot = pipeline.load_repository(
        "https://github.com/pallets/flask",
        linked_workdir,
    )

    assert (
        snapshot.root
        == real_workdir / "extracted" / "pallets-flask-abc123"
    )
    assert (snapshot.root / "app.py").is_file()


def test_invalid_url_fails_before_any_download(monkeypatch, tmp_path):
    def must_not_be_called(*args, **kwargs):
        raise AssertionError("should not download for an invalid URL")

    monkeypatch.setattr(
        pipeline,
        "download_repo_zip",
        must_not_be_called,
    )

    with pytest.raises(InvalidGitHubURL):
        pipeline.load_repository(
            "https://gitlab.com/pallets/flask",
            tmp_path,
        )
