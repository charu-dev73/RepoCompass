from benchmark.core.metrics import (
    summarize,
    summarize_by_repository,
    summarize_strata,
)


def make_result(
    repository_id="repo-a",
    *,
    candidates=(),
    relevant=(),
    ground_truth_size=1,
    explicit_source_path_mentioned=False,
    baseline_candidates=(),
    baseline_relevant=(),
):
    candidates = list(candidates)
    relevant = list(relevant)
    baseline_candidates = list(baseline_candidates)
    baseline_relevant = list(baseline_relevant)
    hit_at_3 = bool(relevant)
    baseline_hit_at_3 = bool(baseline_relevant)

    return {
        "repository_id": repository_id,
        "ground_truth_size": ground_truth_size,
        "explicit_source_path_mentioned": explicit_source_path_mentioned,
        "answered": bool(candidates),
        "candidate_paths": candidates,
        "candidate_count": len(candidates),
        "relevant_candidate_count": len(relevant),
        "matched_files": sorted(relevant),
        "hit_at_1": bool(candidates) and candidates[0] in relevant,
        "hit_at_3": hit_at_3,
        "hit": hit_at_3,
        "baseline_answered": bool(baseline_candidates),
        "baseline_candidate_paths": baseline_candidates,
        "baseline_candidate_count": len(baseline_candidates),
        "baseline_relevant_candidate_count": len(baseline_relevant),
        "baseline_matched_files": sorted(baseline_relevant),
        "baseline_hit_at_1": (
            bool(baseline_candidates)
            and baseline_candidates[0] in baseline_relevant
        ),
        "baseline_hit_at_3": baseline_hit_at_3,
        "baseline_hit": baseline_hit_at_3,
    }


def test_empty_candidate_lists_are_abstentions():
    results = [
        make_result(candidates=[], relevant=[]),
        make_result(candidates=[], relevant=[]),
    ]

    summary = summarize(results)["repocompass"]

    assert summary["issues"] == 2
    assert summary["answered_issues"] == 0
    assert summary["abstentions"] == 2
    assert summary["answer_rate"] == 0.0
    assert summary["coverage"] == 0.0
    assert summary["hit_at_1"] == 0.0
    assert summary["hit_at_3"] == 0.0
    assert summary["overall_hit_rate"] == 0.0
    assert summary["answered_issue_hit_rate"] is None
    assert summary["top_3_hit_rate"] is None
    assert summary["wrong_answer_rate"] is None
    assert summary["candidate_precision"] is None
    assert summary["average_returned_candidates"] == 0.0


def test_one_correct_candidate():
    summary = summarize([
        make_result(
            candidates=["src/app.py"],
            relevant=["src/app.py"],
            baseline_candidates=["src/helper.py"],
            baseline_relevant=[],
        ),
    ])

    repocompass = summary["repocompass"]
    baseline = summary["baseline"]

    assert repocompass["hit_at_1"] == 100.0
    assert repocompass["hit_at_3"] == 100.0
    assert repocompass["candidate_precision"] == 100.0
    assert repocompass["wrong_answer_rate"] == 0.0
    assert repocompass["average_returned_candidates"] == 1.0
    assert baseline["hit_at_1"] == 0.0
    assert baseline["wrong_answer_rate"] == 100.0


def test_three_candidates_with_one_correct_candidate_at_rank_two():
    summary = summarize([
        make_result(
            candidates=[
                "src/helper.py",
                "src/app.py",
                "src/other.py",
            ],
            relevant=["src/app.py"],
        ),
    ])["repocompass"]

    assert summary["hit_at_1"] == 0.0
    assert summary["hit_at_3"] == 100.0
    assert summary["overall_hit_rate"] == 100.0
    assert summary["candidate_precision"] == 33.33
    assert summary["average_returned_candidates"] == 3.0


def test_correct_and_incorrect_candidates_and_abstention():
    results = [
        make_result(
            candidates=["src/app.py", "src/helper.py", "src/other.py"],
            relevant=["src/app.py"],
        ),
        make_result(
            candidates=["src/wrong.py", "src/also_wrong.py"],
            relevant=[],
        ),
        make_result(candidates=[], relevant=[]),
    ]

    summary = summarize(results)["repocompass"]

    assert summary["issues"] == 3
    assert summary["answered_issues"] == 2
    assert summary["abstentions"] == 1
    assert summary["answer_rate"] == 66.67
    assert summary["coverage"] == 66.67
    assert summary["hit_at_1"] == 33.33
    assert summary["hit_at_3"] == 33.33
    assert summary["answered_issue_hit_rate"] == 50.0
    assert summary["top_3_hit_rate"] == 50.0
    assert summary["wrong_answer_rate"] == 50.0
    assert summary["candidate_precision"] == 20.0
    assert summary["average_returned_candidates"] == 1.67


def test_multiple_ground_truth_files():
    summary = summarize([
        make_result(
            candidates=["src/app.py", "src/wrong.py", "src/helper.py"],
            relevant=["src/app.py", "src/helper.py"],
            ground_truth_size=2,
        ),
    ])["repocompass"]

    assert summary["hit_at_3"] == 100.0
    assert summary["candidate_precision"] == 66.67
    assert summary["average_returned_candidates"] == 3.0


def test_abstentions_do_not_count_as_wrong_answers():
    summary = summarize([
        make_result(
            candidates=["src/app.py"],
            relevant=["src/app.py"],
        ),
        make_result(candidates=[], relevant=[]),
    ])["repocompass"]

    assert summary["overall_hit_rate"] == 50.0
    assert summary["answered_issue_hit_rate"] == 100.0
    assert summary["wrong_answer_rate"] == 0.0
    assert summary["abstentions"] == 1


def test_zero_denominators_have_null_metrics():
    summary = summarize([])["repocompass"]

    assert summary["issues"] == 0
    assert summary["answered_issues"] == 0
    assert summary["abstentions"] == 0
    for key in (
        "answer_rate",
        "coverage",
        "hit_at_1",
        "hit_at_3",
        "overall_hit_rate",
        "answered_issue_hit_rate",
        "top_3_hit_rate",
        "wrong_answer_rate",
        "candidate_precision",
        "average_returned_candidates",
    ):
        assert summary[key] is None


def test_stratification_by_ground_truth_size_and_explicit_path():
    results = [
        make_result(
            candidates=["src/app.py"],
            relevant=["src/app.py"],
            ground_truth_size=1,
            explicit_source_path_mentioned=True,
        ),
        make_result(
            candidates=["src/wrong.py"],
            relevant=[],
            ground_truth_size=2,
            explicit_source_path_mentioned=False,
        ),
        make_result(
            candidates=["src/other.py"],
            relevant=[],
            ground_truth_size=3,
            explicit_source_path_mentioned=False,
        ),
    ]

    strata = summarize_strata(results)

    assert strata["by_ground_truth_size"]["one"]["repocompass"]["issues"] == 1
    assert (
        strata["by_ground_truth_size"]["two_or_three"]["repocompass"]["issues"]
        == 2
    )
    assert (
        strata["by_explicit_source_path_mentioned"]["explicit"]["repocompass"][
            "hit_at_3"
        ]
        == 100.0
    )
    assert (
        strata["by_explicit_source_path_mentioned"]["no_explicit"][
            "repocompass"
        ]["hit_at_3"]
        == 0.0
    )


def test_per_repository_aggregation():
    results = [
        make_result(
            "repo-b",
            candidates=["src/app.py"],
            relevant=["src/app.py"],
        ),
        make_result("repo-a", candidates=["src/wrong.py"], relevant=[]),
        make_result("repo-a", candidates=[], relevant=[]),
    ]

    grouped = summarize_by_repository(results)

    assert list(grouped) == ["repo-a", "repo-b"]
    assert grouped["repo-a"]["repocompass"]["coverage"] == 50.0
    assert grouped["repo-a"]["repocompass"]["top_3_hit_rate"] == 0.0
    assert grouped["repo-b"]["repocompass"]["coverage"] == 100.0
    assert grouped["repo-b"]["repocompass"]["top_3_hit_rate"] == 100.0
