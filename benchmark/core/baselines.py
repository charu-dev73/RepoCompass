from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from engine.parse import FileInfo

STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
    "get", "in", "into", "is", "it", "of", "on", "or", "the", "to",
    "with", "add", "change", "fix", "issue", "make", "new", "old",
    "remove", "support", "update", "use", "using", "work", "working",
    "test", "tests", "testing", "docs", "documentation",
})


def _normalize_word(word: str) -> str:
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def _tokens(text: str) -> set[str]:
    split_camel = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    words = re.findall(r"[A-Za-z0-9]+", split_camel.lower())
    result = set()
    for word in words:
        normalized = _normalize_word(word)
        if len(normalized) > 1 and normalized not in STOPWORDS:
            result.add(normalized)
    return result


def _filename_tokens(path: str) -> set[str]:
    return _tokens(Path(path).stem)


def filename_keyword_candidates(
    issue: dict[str, Any],
    files: list[FileInfo],
    limit: int = 3,
) -> list[dict[str, Any]]:
    if limit <= 0 or not files:
        return []

    title_words = _tokens(str(issue.get("title") or ""))
    body_words = _tokens(str(issue.get("body") or ""))
    body_only_words = body_words - title_words

    if not title_words and not body_only_words:
        return []

    results = []
    for info in files:
        path = str(info.path).replace("\\", "/")
        filename_words = _filename_tokens(path)
        title_matches = sorted(title_words & filename_words)
        body_matches = sorted(body_only_words & filename_words)
        score = (2 * len(title_matches)) + len(body_matches)

        if score <= 0:
            continue

        reasons = [
            f"Filename matches issue title: {word}"
            for word in title_matches
        ]
        reasons.extend(
            f"Filename matches issue description: {word}"
            for word in body_matches
        )
        results.append({
            "path": path,
            "score": score,
            "reasons": reasons,
        })

    results.sort(key=lambda result: (-result["score"], result["path"]))
    return results[:limit]
