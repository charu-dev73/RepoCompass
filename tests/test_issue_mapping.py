from pathlib import Path

import pytest

from engine.issue_mapping import (
    _LITERAL_PATH_REASON,
    _NORMALIZED_PATH_REASON,
    map_issue_to_files,
)
from engine.parse import parse_source


def make_file(path, source):
    return parse_source(source, Path(path))


def test_exact_file_path_mention_gets_strong_match():
    files = [
        make_file("src/auth.py", "def authenticate():\n    pass\n"),
        make_file("src/database.py", "def connect():\n    pass\n"),
    ]

    issue = {
        "title": "Fix authentication",
        "body": "The problem occurs in `src/auth.py`.",
    }

    results = map_issue_to_files(issue, files)

    assert results
    assert results[0]["path"] == "src/auth.py"
    assert results[0]["score"] >= 100
    assert "Issue explicitly mentions this file" in results[0]["reasons"]


def test_backticked_function_identifier_matches():
    files = [
        make_file("src/auth.py", "def refresh_token():\n    pass\n"),
        make_file("src/database.py", "def connect():\n    pass\n"),
    ]

    issue = {
        "title": "Fix token refresh",
        "body": "The `refresh_token` function fails.",
    }

    results = map_issue_to_files(issue, files)

    assert results
    assert results[0]["path"] == "src/auth.py"
    assert results[0]["score"] >= 60


def test_filename_match_is_detected():
    files = [
        make_file("src/authentication.py", "def login():\n    pass\n"),
        make_file("src/database.py", "def connect():\n    pass\n"),
    ]

    issue = {"title": "Authentication problem", "body": ""}

    results = map_issue_to_files(issue, files)

    assert results
    assert results[0]["path"] == "src/authentication.py"


def test_returns_no_results_without_matching_evidence():
    files = [
        make_file("src/database.py", "def connect():\n    pass\n"),
    ]

    issue = {"title": "Fix the issue", "body": None}

    assert map_issue_to_files(issue, files) == []


def test_returns_no_results_for_empty_files():
    issue = {
        "title": "Fix authentication",
        "body": "Token refresh is broken.",
    }

    assert map_issue_to_files(issue, []) == []


def test_non_positive_limit_returns_empty():
    files = [
        make_file("src/auth.py", "def authenticate():\n    pass\n"),
    ]

    issue = {"title": "Fix authentication"}

    assert map_issue_to_files(issue, files, limit=0) == []


def test_results_are_deterministic():
    first = make_file("src/auth.py", "def authenticate():\n    pass\n")
    second = make_file("lib/auth.py", "def authenticate():\n    pass\n")

    issue = {"title": "Authentication problem", "body": ""}

    result_one = map_issue_to_files(issue, [first, second])
    result_two = map_issue_to_files(issue, [second, first])

    assert result_one == result_two


def test_respects_result_limit():
    files = [
        make_file(
            f"src/authentication_{number}.py",
            "def authenticate():\n    pass\n",
        )
        for number in range(5)
    ]

    issue = {"title": "Authentication problem", "body": ""}

    results = map_issue_to_files(issue, files, limit=2)

    assert len(results) == 2


def test_test_files_receive_lower_score():
    implementation = make_file(
        "src/auth.py",
        "def authenticate():\n    pass\n",
    )

    test_file = make_file(
        "tests/test_auth.py",
        "def test_authenticate():\n    pass\n",
    )

    issue = {"title": "Auth problem", "body": ""}

    results = map_issue_to_files(issue, [implementation, test_file])

    scores = {result["path"]: result["score"] for result in results}

    assert scores["src/auth.py"] > scores["tests/test_auth.py"]


def test_class_identifier_matches():
    files = [
        make_file("src/auth.py", "class TokenManager:\n    pass\n"),
        make_file("src/database.py", "class DatabaseConnection:\n    pass\n"),
    ]

    issue = {
        "title": "Token manager is failing",
        "body": "The `TokenManager` class raises an exception.",
    }

    results = map_issue_to_files(issue, files)

    assert results
    assert results[0]["path"] == "src/auth.py"
    assert any("TokenManager" in reason for reason in results[0]["reasons"])


def test_identifier_matching_handles_snake_case():
    files = [
        make_file("src/auth.py", "class TokenManager:\n    pass\n"),
    ]

    issue = {
        "title": "Token manager failure",
        "body": "The `token_manager` class is failing.",
    }

    results = map_issue_to_files(issue, files)

    assert results
    assert results[0]["path"] == "src/auth.py"


def test_issue_body_matches_module_docstring():
    files = [
        make_file(
            "src/security.py",
            '"""Handles token refresh and credential validation."""\n'
            "def validate():\n    pass\n",
        ),
        make_file(
            "src/database.py",
            '"""Manages database connections."""\n'
            "def connect():\n    pass\n",
        ),
    ]

    issue = {
        "title": "Authentication fails",
        "body": "Token refresh breaks when credentials expire.",
    }

    results = map_issue_to_files(issue, files)

    assert results
    assert results[0]["path"] == "src/security.py"
    assert any("Docstring" in reason for reason in results[0]["reasons"])


def test_stronger_filename_match_ranks_above_weak_docstring_match():
    files = [
        make_file(
            "src/security.py",
            '"""Handles token refresh and credential validation."""\n',
        ),
        make_file(
            "src/token_refresh.py",
            '"""Handles background processing."""\n',
        ),
    ]

    issue = {
        "title": "Token refresh fails",
        "body": "",
    }

    results = map_issue_to_files(issue, files)

    assert results
    assert results[0]["path"] == "src/token_refresh.py"


def test_unrelated_file_does_not_get_recommended():
    files = [
        make_file(
            "src/security.py",
            '"""Handles token refresh and credential validation."""\n',
        ),
        make_file(
            "src/database.py",
            '"""Manages database connections."""\n',
        ),
    ]

    issue = {
        "title": "Improve image rendering",
        "body": "The canvas rendering is slow.",
    }

    results = map_issue_to_files(issue, files)

    assert results == []


def test_multiple_relevant_files_are_ranked_deterministically():
    files = [
        make_file(
            "src/security.py",
            '"""Handles token refresh and credential validation."""\n',
        ),
        make_file(
            "src/token_refresh.py",
            "def refresh_token():\n    pass\n",
        ),
        make_file(
            "src/database.py",
            '"""Manages database connections."""\n',
        ),
    ]

    issue = {
        "title": "Token refresh fails",
        "body": "The refresh_token operation breaks.",
    }

    first = map_issue_to_files(issue, files)
    second = map_issue_to_files(issue, list(reversed(files)))

    assert first == second
    assert first[0]["path"] == "src/token_refresh.py"


def test_singular_issue_word_matches_plural_filename():
    files = [
        make_file(
            "src/credential.py",
            "def validate_credential():\n    pass\n",
        ),
        make_file(
            "src/database.py",
            "def connect():\n    pass\n",
        ),
    ]

    issue = {
        "title": "Credentials validation fails",
        "body": "",
    }

    results = map_issue_to_files(issue, files)

    assert results
    assert results[0]["path"] == "src/credential.py"


def test_plural_issue_word_matches_singular_docstring():
    files = [
        make_file(
            "src/security.py",
            '"""Handles credential validation."""\n',
        ),
        make_file(
            "src/database.py",
            '"""Manages database connections."""\n',
        ),
    ]

    issue = {
        "title": "Authentication problem",
        "body": "Credentials are rejected unexpectedly.",
    }

    results = map_issue_to_files(issue, files)

    assert results
    assert results[0]["path"] == "src/security.py"


def test_plural_normalization_does_not_change_exact_identifiers():
    files = [
        make_file(
            "src/auth.py",
            "def refresh_tokens():\n    pass\n",
        ),
    ]

    issue = {
        "title": "Token refresh fails",
        "body": "The `refresh_tokens` function is broken.",
    }

    results = map_issue_to_files(issue, files)

    assert results
    assert results[0]["path"] == "src/auth.py"
    assert any(
        "Defines the mentioned identifier `refresh_tokens`" in reason
        for reason in results[0]["reasons"]
    )


def test_generic_request_words_do_not_create_recommendations():
    files = [
        make_file(
            "src/utils.py",
            "def get_response_body():\n"
            "    pass\n"
            "def set_default_content():\n"
            "    pass\n",
        ),
        make_file(
            "src/cookies.py",
            "def create_request():\n"
            "    pass\n"
            "def remove_response():\n"
            "    pass\n",
        ),
        make_file(
            "src/sessions.py",
            "def get_user_session():\n"
            "    pass\n",
        ),
    ]

    issue = {
        "title": "Documentation for stream parameter is ambiguous",
        "body": (
            "The request body and response content are unclear. "
            "The default value should be explained to the user."
        ),
    }

    assert map_issue_to_files(issue, files) == []


def test_generic_ssl_documentation_words_do_not_create_recommendations():
    files = [
        make_file(
            "src/exceptions.py",
            '"""Handles request exceptions and errors."""\n'
            "class RequestException:\n"
            "    pass\n",
        ),
        make_file(
            "tests/test_help.py",
            "def test_request_help():\n"
            "    pass\n",
        ),
        make_file(
            "src/status_codes.py",
            '"""Contains common response status values."""\n',
        ),
        make_file(
            "src/adapters.py",
            "def get_response():\n"
            "    pass\n",
        ),
    ]

    issue = {
        "title": (
            "Documentation suggestion: Add troubleshooting guidance "
            "for common SSL verification errors"
        ),
        "body": (
            "Please add documentation explaining common errors and "
            "how users can troubleshoot verification problems."
        ),
    }

    assert map_issue_to_files(issue, files) == []


def test_directory_name_alone_does_not_create_recommendation():
    files = [
        make_file(
            "src/auth/security.py",
            "def perform_check():\n"
            "    pass\n",
        ),
        make_file(
            "src/database/connection.py",
            "def open_connection():\n"
            "    pass\n",
        ),
    ]

    issue = {
        "title": "Authentication problem",
        "body": "",
    }

    assert map_issue_to_files(issue, files) == []


@pytest.mark.parametrize(
    "mention",
    [
        "a/src/auth.py",
        "b/src/auth.py",
        ".../src/auth.py",
        "auth.py",
    ],
)
def test_normalized_path_mentions_resolve_to_repository_files(mention):
    files = [make_file("src/auth.py", "def authenticate():\n    pass\n")]

    issue = {
        "title": "Unrelated title",
        "body": f"The failure is in `{mention}`.",
    }

    results = map_issue_to_files(issue, files)

    assert results
    assert results[0]["path"] == "src/auth.py"
    assert _NORMALIZED_PATH_REASON in results[0]["reasons"]


@pytest.mark.parametrize(
    "mention",
    [
        "site-packages/other.py",
        "node_modules/other.py",
        ".venv/lib/python3.14/site-packages/src/auth.py",
    ],
)
def test_external_path_mentions_do_not_create_recommendations(mention):
    files = [
        make_file("src/auth.py", "def authenticate():\n    pass\n"),
        make_file("src/other.py", "def other():\n    pass\n"),
    ]

    issue = {
        "title": "Unrelated title",
        "body": f"See {mention} for details.",
    }

    assert map_issue_to_files(issue, files) == []


def test_diff_prefix_does_not_overstrip_to_root_file():
    files = [
        make_file("b/auth.py", "def authenticate():\n    pass\n"),
        make_file("auth.py", "def root_authenticate():\n    pass\n"),
    ]

    issue = {
        "title": "Unrelated title",
        "body": "The failure is in `a/b/auth.py`.",
    }

    results = map_issue_to_files(issue, files)

    assert results
    assert results[0]["path"] == "b/auth.py"
    assert _NORMALIZED_PATH_REASON in results[0]["reasons"]


def test_relative_prefix_a_path_does_not_overstrip_to_root_file():
    files = [
        make_file("a/auth.py", "def authenticate():\n    pass\n"),
        make_file("auth.py", "def root_authenticate():\n    pass\n"),
    ]

    issue = {
        "title": "Unrelated title",
        "body": "The failure is in `./a/auth.py`.",
    }

    results = map_issue_to_files(issue, files)

    assert results
    assert results[0]["path"] == "a/auth.py"
    assert _NORMALIZED_PATH_REASON in results[0]["reasons"]


def test_parent_relative_path_resolves_to_repository_file():
    files = [
        make_file("src/auth.py", "def authenticate():\n    pass\n"),
        make_file("auth.py", "def root_authenticate():\n    pass\n"),
    ]

    issue = {
        "title": "Unrelated title",
        "body": "The failure is in `../src/auth.py`.",
    }

    results = map_issue_to_files(issue, files)

    assert results
    assert results[0]["path"] == "src/auth.py"
    assert _NORMALIZED_PATH_REASON in results[0]["reasons"]


def test_ambiguous_basename_path_is_not_confidently_mapped():
    files = [
        make_file("src/auth.py", "def authenticate():\n    pass\n"),
        make_file("lib/auth.py", "def authorize():\n    pass\n"),
    ]

    issue = {
        "title": "Unrelated title",
        "body": "The failure is in `auth.py`.",
    }

    assert map_issue_to_files(issue, files) == []


def test_literal_nested_path_precedes_root_basename():
    files = [
        make_file("a/b/auth.py", "def authenticate():\n    pass\n"),
        make_file("auth.py", "def root_authenticate():\n    pass\n"),
    ]

    issue = {
        "title": "Unrelated title",
        "body": "The failure is in `a/b/auth.py`.",
    }

    results = map_issue_to_files(issue, files)

    assert results
    assert results[0]["path"] == "a/b/auth.py"
    assert _LITERAL_PATH_REASON in results[0]["reasons"]


def test_literal_a_prefix_path_matches_exact_repo_path():
    files = [
        make_file("auth.py", "def authenticate():\n    pass\n"),
        make_file("a/auth.py", "def authenticate_exact():\n    pass\n"),
    ]

    issue = {
        "title": "Unrelated title",
        "body": "The failure is in `a/auth.py`.",
    }

    results = map_issue_to_files(issue, files)

    assert results
    assert results[0]["path"] == "a/auth.py"
    assert {
        result["path"]
        for result in results
        if "Issue explicitly mentions this file" in result["reasons"]
    } == {"a/auth.py"}


def test_external_path_mention_does_not_create_recommendation():
    files = [make_file("src/auth.py", "def authenticate():\n    pass\n")]

    issue = {
        "title": "Unrelated title",
        "body": "See site-packages/other.py for details.",
    }

    assert map_issue_to_files(issue, files) == []


def test_exact_test_file_mention_is_not_penalized():
    files = [
        make_file(
            "src/auth.py",
            "def authenticate():\n    pass\n",
        ),
        make_file(
            "tests/test_auth.py",
            "def test_authenticate():\n    pass\n",
        ),
    ]

    issue = {
        "title": "Authentication fails",
        "body": (
            "The `authenticate` function fails. "
            "Reproduce with tests/test_auth.py."
        ),
    }

    results = map_issue_to_files(issue, files)
    scores = {result["path"]: result["score"] for result in results}

    assert results
    assert results[0]["path"] == "tests/test_auth.py"
    assert scores["tests/test_auth.py"] >= 100
    assert _LITERAL_PATH_REASON in results[0]["reasons"]


def test_explicit_test_file_mention_ranks_above_production_filename_match():
    files = [
        make_file(
            "src/auth.py",
            "def login():\n    pass\n",
        ),
        make_file(
            "tests/test_auth.py",
            "def test_login():\n    pass\n",
        ),
    ]

    issue = {
        "title": "Authentication regression",
        "body": "Update tests/test_auth.py for the new behavior.",
    }

    results = map_issue_to_files(issue, files)

    assert results
    assert results[0]["path"] == "tests/test_auth.py"
    assert _LITERAL_PATH_REASON in results[0]["reasons"]


def test_production_and_corresponding_test_path_evidence_both_survive():
    files = [
        make_file(
            "src/auth.py",
            "def authenticate():\n    pass\n",
        ),
        make_file(
            "tests/test_auth.py",
            "def test_authenticate():\n    pass\n",
        ),
    ]

    issue = {
        "title": "Authentication fails",
        "body": (
            "The failure is in src/auth.py and tests/test_auth.py."
        ),
    }

    results = map_issue_to_files(issue, files)
    scores = {result["path"]: result["score"] for result in results}

    assert [result["path"] for result in results] == [
        "src/auth.py",
        "tests/test_auth.py",
    ]
    assert scores["src/auth.py"] >= 100
    assert scores["tests/test_auth.py"] >= 100
    assert all(
        _LITERAL_PATH_REASON in result["reasons"]
        for result in results
    )


def test_generic_testing_mention_still_demotes_unidentified_test_file():
    files = [
        make_file(
            "src/auth.py",
            "def login():\n    pass\n",
        ),
        make_file(
            "tests/test_auth.py",
            "def test_login():\n    pass\n",
        ),
    ]

    issue = {
        "title": "Auth testing coverage",
        "body": "Improve testing for auth behavior.",
    }

    results = map_issue_to_files(issue, files)
    scores = {result["path"]: result["score"] for result in results}

    assert results
    assert results[0]["path"] == "src/auth.py"
    assert scores["src/auth.py"] > scores["tests/test_auth.py"]
