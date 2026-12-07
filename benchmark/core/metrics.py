from __future__ import annotations

from typing import Any, Mapping


def _percent(numerator: int, denominator: int) -> float | None:
    if denominator == 0:
        return None
    return round(100.0 * numerator / denominator, 2)


def _average(numerator: int, denominator: int) -> float | None:
    if denominator == 0:
        return None
    return round(numerator / denominator, 2)


def _metrics_for(
    results: list[Mapping[str, Any]],
    prefix: str = "",
) -> dict[str, Any]:
    answered_key = f"{prefix}answered"
    hit_at_1_key = f"{prefix}hit_at_1"
    hit_at_3_key = f"{prefix}hit_at_3"
    candidate_count_key = f"{prefix}candidate_count"
    relevant_count_key = f"{prefix}relevant_candidate_count"

    total = len(results)
    answered_results = [result for result in results if result[answered_key]]
    answered = len(answered_results)
    abstentions = total - answered
    hits_at_1 = sum(1 for result in results if result[hit_at_1_key])
    hits_at_3 = sum(1 for result in results if result[hit_at_3_key])
    answered_hits = sum(
        1 for result in answered_results if result[hit_at_3_key]
    )
    wrong_answers = answered - answered_hits
    candidate_count = sum(
        int(result[candidate_count_key]) for result in results
    )
    relevant_candidate_count = sum(
        int(result[relevant_count_key]) for result in results
    )

    return {
        "issues": total,
        "answered_issues": answered,
        "abstentions": abstentions,
        "hits": hits_at_3,
        "answered_hits": answered_hits,
        "answer_rate": _percent(answered, total),
        "coverage": _percent(answered, total),
        "hit_at_1": _percent(hits_at_1, total),
        "hit_at_3": _percent(hits_at_3, total),
        "overall_hit_rate": _percent(hits_at_3, total),
        "answered_issue_hit_rate": _percent(answered_hits, answered),
        "top_3_hit_rate": _percent(answered_hits, answered),
        "wrong_answer_rate": _percent(wrong_answers, answered),
        "candidate_precision": _percent(
            relevant_candidate_count,
            candidate_count,
        ),
        "average_returned_candidates": _average(candidate_count, total),
    }


def summarize(
    results: list[Mapping[str, Any]],
) -> dict[str, Any]:
    return {
        "repocompass": _metrics_for(results),
        "baseline": _metrics_for(results, "baseline_"),
    }


def summarize_by_repository(
    results: list[Mapping[str, Any]],
) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for result in results:
        grouped.setdefault(result["repository_id"], []).append(result)

    return {
        repository_id: summarize(grouped[repository_id])
        for repository_id in sorted(grouped)
    }


def _by_ground_truth_size(result: Mapping[str, Any]) -> str:
    return "one" if int(result["ground_truth_size"]) == 1 else "two_or_three"


def _by_explicit_source_path(result: Mapping[str, Any]) -> str:
    return (
        "explicit"
        if result["explicit_source_path_mentioned"]
        else "no_explicit"
    )


def _grouped_summary(
    results: list[Mapping[str, Any]],
    key_function: Any,
    groups: tuple[str, ...],
) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = {
        group: [] for group in groups
    }
    for result in results:
        grouped[key_function(result)].append(result)

    return {
        group: summarize(grouped[group])
        for group in groups
    }


def summarize_strata(
    results: list[Mapping[str, Any]],
) -> dict[str, dict[str, dict[str, Any]]]:
    return {
        "by_ground_truth_size": _grouped_summary(
            results,
            _by_ground_truth_size,
            ("one", "two_or_three"),
        ),
        "by_explicit_source_path_mentioned": _grouped_summary(
            results,
            _by_explicit_source_path,
            ("explicit", "no_explicit"),
        ),
    }
