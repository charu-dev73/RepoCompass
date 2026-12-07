from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from benchmark.core import metrics

REPORT_SCHEMA_VERSION = 2


def build_report(
    data: dict[str, Any],
    issue_results: list[dict[str, Any]],
    reproducibility_metadata: dict[str, Any],
) -> dict[str, Any]:
    report = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "dataset_schema_version": data["schema_version"],
        "reproducibility": reproducibility_metadata,
        "method": dict(data["method"]),
        "repository_count": len(data["repositories"]),
        "summary": metrics.summarize(issue_results),
        "stratified": metrics.summarize_strata(issue_results),
        "per_repository": metrics.summarize_by_repository(issue_results),
        "issues": issue_results,
    }
    if "provenance" in reproducibility_metadata:
        report["provenance"] = reproducibility_metadata["provenance"]
    return report


def render_report(report: dict[str, Any]) -> str:
    return json.dumps(
        report,
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    ) + "\n"


def write_report(report: dict[str, Any], path: Path) -> None:
    Path(path).write_text(render_report(report), encoding="utf-8")
