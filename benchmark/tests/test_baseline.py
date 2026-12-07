from pathlib import Path

from engine.parse import parse_source

from benchmark.core.baselines import filename_keyword_candidates


def test_filename_keyword_candidates(tmp_path):
    files = [
        parse_source("", Path("src/refresh_token.py")),
        parse_source("", Path("src/helper.py")),
    ]
    issue = {
        "title": "Refresh token problem",
        "body": "The refresh flow is broken.",
    }

    candidates = filename_keyword_candidates(issue, files, limit=3)

    assert [candidate["path"] for candidate in candidates] == [
        "src/refresh_token.py",
    ]
    assert candidates[0]["score"] == 4
    assert "Filename matches issue title: refresh" in candidates[0]["reasons"]


def test_stopwords_do_not_produce_candidates():
    files = [parse_source("", Path("src/update.py"))]
    issue = {"title": "Fix the update", "body": ""}

    assert filename_keyword_candidates(issue, files, limit=3) == []


def test_baseline_break_ties_by_path():
    files = [
        parse_source("", Path("src/beta.py")),
        parse_source("", Path("src/alpha.py")),
    ]
    issue = {"title": "Alpha beta", "body": ""}

    candidates = filename_keyword_candidates(issue, files, limit=3)

    assert [candidate["path"] for candidate in candidates] == [
        "src/alpha.py",
        "src/beta.py",
    ]


def test_baseline_limit_and_empty_inputs():
    files = [
        parse_source("", Path("alpha.py")),
        parse_source("", Path("beta.py")),
    ]
    issue = {"title": "alpha beta", "body": ""}

    assert len(filename_keyword_candidates(issue, files, limit=1)) == 1
    assert filename_keyword_candidates(issue, files, limit=0) == []
    assert filename_keyword_candidates(issue, [], limit=3) == []
