from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any, Iterator

SCHEMA_VERSION = 2
EXCLUSIONS_SCHEMA_VERSION = 2
CANDIDATE_LIMIT = 3
PATH_FORMAT = "posix-relative-to-repository-root"
GROUND_TRUTH_DEFINITION = (
    "merged fix PR changed files with documented issue relationships"
)
REPOSITORY_CATEGORIES = frozenset({
    "application",
    "library",
    "cli_tool",
    "other",
})
_NAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")
_REPOSITORY_PATTERN = re.compile(
    r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$"
)
_SHA_PATTERN = re.compile(r"^[0-9a-f]{40}$")
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class DatasetValidationError(ValueError):
    pass


def _fail(errors: list[str], path: str, message: str) -> None:
    errors.append(f"{path}: {message}")


def _mapping(
    value: Any,
    path: str,
    errors: list[str],
) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        _fail(errors, path, "must be an object")
        return None
    return value


def _list(
    value: Any,
    path: str,
    errors: list[str],
) -> list[Any] | None:
    if not isinstance(value, list):
        _fail(errors, path, "must be an array")
        return None
    return value


def _string(
    value: Any,
    path: str,
    errors: list[str],
    *,
    allow_empty: bool = False,
) -> str | None:
    if not isinstance(value, str):
        _fail(errors, path, "must be a string")
        return None
    if not value and not allow_empty:
        _fail(errors, path, "must not be empty")
        return None
    return value


def _positive_int(
    value: Any,
    path: str,
    errors: list[str],
) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        _fail(errors, path, "must be a positive integer")
        return None
    return value


def _exact_int(
    value: Any,
    expected: int,
    path: str,
    errors: list[str],
) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value != expected:
        _fail(errors, path, f"must be {expected}")
        return None
    return value


def _bool(
    value: Any,
    path: str,
    errors: list[str],
) -> bool | None:
    if not isinstance(value, bool):
        _fail(errors, path, "must be a boolean")
        return None
    return value


def _ground_truth_size(
    value: Any,
    path: str,
    errors: list[str],
) -> int | None:
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not 1 <= value <= 3
    ):
        _fail(errors, path, "must be an integer from 1 to 3")
        return None
    return value


def _sha(
    value: Any,
    path: str,
    errors: list[str],
) -> str | None:
    text = _string(value, path, errors)
    if text is None:
        return None
    if not _SHA_PATTERN.fullmatch(text):
        _fail(errors, path, "must be 40 lowercase hex characters")
        return None
    return text


def _sha256(
    value: Any,
    path: str,
    errors: list[str],
) -> str | None:
    text = _string(value, path, errors)
    if text is None:
        return None
    if not _SHA256_PATTERN.fullmatch(text):
        _fail(errors, path, "must be 64 lowercase hex characters")
        return None
    return text


def _date(
    value: Any,
    path: str,
    errors: list[str],
) -> str | None:
    if value is None:
        return None
    text = _string(value, path, errors)
    if text is None:
        return None
    if not _DATE_PATTERN.fullmatch(text):
        _fail(errors, path, "must use YYYY-MM-DD")
        return None
    return text


def normalize_path(value: Any) -> str | None:
    if not isinstance(value, str) or not value:
        return None

    text = value.replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]

    parts = text.split("/")
    if (
        not text
        or text.startswith("/")
        or re.match(r"^[A-Za-z]:", text)
        or ".." in parts
        or any(part in ("", ".") for part in parts)
    ):
        return None

    return text


def _path(
    value: Any,
    path: str,
    errors: list[str],
) -> str | None:
    normalized = normalize_path(value)
    if normalized is None:
        _fail(
            errors,
            path,
            "must be a normalized POSIX path relative to the repository root",
        )
        return None
    if value != normalized:
        _fail(errors, path, "path is not normalized")
        return None
    return normalized


def _url(
    value: Any,
    expected: str,
    path: str,
    errors: list[str],
) -> str | None:
    text = _string(value, path, errors)
    if text is None:
        return None
    if text.rstrip("/") != expected:
        _fail(errors, path, f"must be {expected}")
        return None
    return text


def _cache_keys(
    value: Any,
    path: str,
    errors: list[str],
    fields: tuple[str, ...],
) -> dict[str, str] | None:
    keys = _mapping(value, path, errors)
    if keys is None:
        return None

    result: dict[str, str] = {}
    for field in fields:
        text = _string(keys.get(field), f"{path}.{field}", errors)
        if text is not None:
            result[field] = text
    return result


def _validate_method(
    data: dict[str, Any],
    result: dict[str, Any],
    errors: list[str],
) -> None:
    method = _mapping(data.get("method"), "method", errors)
    if method is None:
        return

    _exact_int(
        method.get("candidate_limit"),
        CANDIDATE_LIMIT,
        "method.candidate_limit",
        errors,
    )
    _string(
        method.get("path_format"),
        "method.path_format",
        errors,
    )
    if method.get("path_format") != PATH_FORMAT:
        _fail(
            errors,
            "method.path_format",
            f"must be {PATH_FORMAT}",
        )

    definition = _string(
        method.get("ground_truth_definition"),
        "method.ground_truth_definition",
        errors,
    )
    if definition is not None and definition != GROUND_TRUTH_DEFINITION:
        _fail(
            errors,
            "method.ground_truth_definition",
            f"must be {GROUND_TRUTH_DEFINITION}",
        )

    result["method"] = {
        "candidate_limit": CANDIDATE_LIMIT,
        "path_format": PATH_FORMAT,
        "ground_truth_definition": GROUND_TRUTH_DEFINITION,
    }


def _validate_repositories(
    data: dict[str, Any],
    result: dict[str, Any],
    errors: list[str],
) -> dict[str, dict[str, Any]]:
    repositories = _list(data.get("repositories"), "repositories", errors)
    if repositories is None:
        return {}

    validated: list[dict[str, Any]] = []
    index: dict[str, dict[str, Any]] = {}
    seen: set[str] = set()

    for position, raw in enumerate(repositories):
        path = f"repositories[{position}]"
        repo = _mapping(raw, path, errors)
        if repo is None:
            continue

        repo_id = _string(repo.get("id"), f"{path}.id", errors)
        owner = _string(repo.get("owner"), f"{path}.owner", errors)
        name = _string(repo.get("name"), f"{path}.name", errors)

        for field, value in (("owner", owner), ("name", name)):
            if value is not None and not _NAME_PATTERN.fullmatch(value):
                _fail(errors, f"{path}.{field}", "contains invalid characters")

        category = _string(repo.get("category"), f"{path}.category", errors)
        if category is not None and category not in REPOSITORY_CATEGORIES:
            _fail(
                errors,
                f"{path}.category",
                "is not a supported category",
            )

        _string(
            repo.get("default_branch"),
            f"{path}.default_branch",
            errors,
        )

        if repo_id is not None:
            if repo_id in seen:
                _fail(errors, f"{path}.id", "is duplicated")
            else:
                seen.add(repo_id)

        expected_url = (
            f"https://github.com/{owner}/{name}"
            if owner is not None and name is not None
            else ""
        )
        _url(repo.get("url"), expected_url, f"{path}.url", errors)

        if repo_id is None:
            continue

        clean = {
            "id": repo_id,
            "owner": owner,
            "name": name,
            "url": repo.get("url"),
            "category": category,
            "default_branch": repo.get("default_branch"),
        }
        validated.append(clean)
        index[repo_id] = clean

    result["repositories"] = validated
    return index


def _validate_path_list(
    value: Any,
    path: str,
    errors: list[str],
    *,
    require_python: bool = False,
) -> list[str]:
    values = _list(value, path, errors)
    if values is None:
        return []

    normalized: list[str] = []
    for position, raw in enumerate(values):
        item_path = f"{path}[{position}]"
        text = _path(raw, item_path, errors)
        if text is None:
            continue
        if require_python and not text.endswith(".py"):
            _fail(errors, item_path, "must end with .py")
            continue
        normalized.append(text)
    return normalized


def _validate_excluded_list(
    value: Any,
    path: str,
    errors: list[str],
) -> list[dict[str, str]]:
    values = _list(value, path, errors)
    if values is None:
        return []

    normalized: list[dict[str, str]] = []
    for position, raw in enumerate(values):
        item_path = f"{path}[{position}]"
        item = _mapping(raw, item_path, errors)
        if item is None:
            continue

        text = _path(item.get("path"), f"{item_path}.path", errors)
        reason = _string(item.get("reason"), f"{item_path}.reason", errors)
        if text is not None and reason is not None:
            normalized.append({"path": text, "reason": reason})
    return normalized


def _validate_ground_truth(
    value: Any,
    path: str,
    errors: list[str],
) -> dict[str, Any] | None:
    ground_truth = _mapping(value, path, errors)
    if ground_truth is None:
        return None

    production = _validate_path_list(
        ground_truth.get("production_python_files"),
        f"{path}.production_python_files",
        errors,
        require_python=True,
    )
    if not production:
        _fail(
            errors,
            f"{path}.production_python_files",
            "must contain at least one production Python file",
        )

    documentation = _validate_path_list(
        ground_truth.get("documentation_files"),
        f"{path}.documentation_files",
        errors,
    )
    test_only = _validate_excluded_list(
        ground_truth.get("test_only_files"),
        f"{path}.test_only_files",
        errors,
    )
    unrelated = _validate_excluded_list(
        ground_truth.get("unrelated_files"),
        f"{path}.unrelated_files",
        errors,
    )

    verification = _mapping(
        ground_truth.get("verification"),
        f"{path}.verification",
        errors,
    )
    verification_result: dict[str, Any] | None = None
    if verification is not None:
        allowed_keys = {
            "verification_status",
            "verification_method",
            "evidence_checked_on",
        }
        forbidden_keys = {"reviewer", "reviewed_at"}
        for key in sorted(verification):
            key_path = f"{path}.verification.{key}"
            if key in forbidden_keys:
                _fail(errors, key_path, "is forbidden")
            elif key not in allowed_keys:
                _fail(errors, key_path, "is not allowed")

        status = _string(
            verification.get("verification_status"),
            f"{path}.verification.verification_status",
            errors,
        )
        if status is not None and status != "evidence_checked":
            _fail(
                errors,
                f"{path}.verification.verification_status",
                "must be evidence_checked",
            )
        method = _string(
            verification.get("verification_method"),
            f"{path}.verification.verification_method",
            errors,
        )
        if method is not None and method != "api_and_patch_inspection":
            _fail(
                errors,
                f"{path}.verification.verification_method",
                "must be api_and_patch_inspection",
            )
        evidence_checked_on = verification.get("evidence_checked_on")
        if evidence_checked_on is None:
            _fail(
                errors,
                f"{path}.verification.evidence_checked_on",
                "must use YYYY-MM-DD",
            )
        else:
            evidence_checked_on = _date(
                evidence_checked_on,
                f"{path}.verification.evidence_checked_on",
                errors,
            )
        if (
            status is not None
            and method is not None
            and evidence_checked_on is not None
        ):
            verification_result = {
                "verification_status": status,
                "verification_method": method,
                "evidence_checked_on": evidence_checked_on,
            }

    if verification_result is None:
        return None

    return {
        "production_python_files": production,
        "documentation_files": documentation,
        "test_only_files": test_only,
        "unrelated_files": unrelated,
        "verification": verification_result,
    }


def _validate_issues(
    data: dict[str, Any],
    result: dict[str, Any],
    repo_index: dict[str, dict[str, Any]],
    errors: list[str],
) -> None:
    issues = _list(data.get("issues"), "issues", errors)
    if issues is None:
        return

    validated: list[dict[str, Any]] = []
    ids: set[str] = set()

    for position, raw in enumerate(issues):
        path = f"issues[{position}]"
        issue = _mapping(raw, path, errors)
        if issue is None:
            continue

        issue_id = _string(issue.get("id"), f"{path}.id", errors)
        repository_id = _string(
            issue.get("repository_id"),
            f"{path}.repository_id",
            errors,
        )
        number = _positive_int(issue.get("number"), f"{path}.number", errors)
        title = _string(issue.get("title"), f"{path}.title", errors)
        body = _string(issue.get("body"), f"{path}.body", errors, allow_empty=True)
        state = _string(issue.get("state"), f"{path}.state", errors)
        if state is not None and state != "closed":
            _fail(errors, f"{path}.state", "must be closed")

        closed_at = _date(issue.get("closed_at"), f"{path}.closed_at", errors)
        base_commit = _sha(issue.get("base_commit"), f"{path}.base_commit", errors)
        archive_sha256 = _sha256(
            issue.get("archive_sha256"),
            f"{path}.archive_sha256",
            errors,
        )
        explicit_source_path_mentioned = _bool(
            issue.get("explicit_source_path_mentioned"),
            f"{path}.explicit_source_path_mentioned",
            errors,
        )
        ground_truth_size = _ground_truth_size(
            issue.get("ground_truth_size"),
            f"{path}.ground_truth_size",
            errors,
        )

        labels = _list(issue.get("labels"), f"{path}.labels", errors)
        clean_labels: list[str] = []
        if labels is not None:
            for label_position, label in enumerate(labels):
                clean_label = _string(
                    label,
                    f"{path}.labels[{label_position}]",
                    errors,
                )
                if clean_label is not None:
                    clean_labels.append(clean_label)

        cache_keys = _cache_keys(
            issue.get("cache_keys"),
            f"{path}.cache_keys",
            errors,
            ("base_archive",),
        )

        repo = repo_index.get(repository_id) if repository_id is not None else None
        if repository_id is not None and repo is None:
            _fail(
                errors,
                f"{path}.repository_id",
                "does not reference a repository",
            )

        if issue_id is not None:
            if issue_id in ids:
                _fail(errors, f"{path}.id", "is duplicated")
            else:
                ids.add(issue_id)

        expected_issue_url = (
            f"https://github.com/{repo['owner']}/{repo['name']}/issues/{number}"
            if repo is not None and number is not None
            else ""
        )
        issue_url = _url(
            issue.get("url"),
            expected_issue_url,
            f"{path}.url",
            errors,
        )

        fix_pr = _mapping(issue.get("fix_pr"), f"{path}.fix_pr", errors)
        clean_fix_pr: dict[str, Any] | None = None
        changed_files: list[str] = []
        if fix_pr is not None:
            pr_number = _positive_int(
                fix_pr.get("number"),
                f"{path}.fix_pr.number",
                errors,
            )
            merge_commit = _sha(
                fix_pr.get("merge_commit"),
                f"{path}.fix_pr.merge_commit",
                errors,
            )
            expected_pr_url = (
                f"https://github.com/{repo['owner']}/{repo['name']}/pull/{pr_number}"
                if repo is not None and pr_number is not None
                else ""
            )
            pr_url = _url(
                fix_pr.get("url"),
                expected_pr_url,
                f"{path}.fix_pr.url",
                errors,
            )
            changed_files = _validate_path_list(
                fix_pr.get("changed_files"),
                f"{path}.fix_pr.changed_files",
                errors,
            )
            if not changed_files:
                _fail(
                    errors,
                    f"{path}.fix_pr.changed_files",
                    "must contain at least one file",
                )
            pr_cache_keys = _cache_keys(
                fix_pr.get("cache_keys"),
                f"{path}.fix_pr.cache_keys",
                errors,
                ("issue", "pull_request", "pull_request_files"),
            )
            clean_fix_pr = {
                "number": pr_number,
                "url": pr_url,
                "merge_commit": merge_commit,
                "changed_files": changed_files,
                "cache_keys": pr_cache_keys,
            }

        ground_truth = _validate_ground_truth(
            issue.get("ground_truth"),
            f"{path}.ground_truth",
            errors,
        )
        if ground_truth is not None and changed_files:
            changed_set = set(changed_files)
            categories: dict[str, str] = {}
            for category in (
                "production_python_files",
                "documentation_files",
                "test_only_files",
                "unrelated_files",
            ):
                entries = ground_truth[category]
                for entry in entries:
                    entry_path = (
                        entry if isinstance(entry, str) else entry["path"]
                    )
                    if entry_path in categories:
                        _fail(
                            errors,
                            f"{path}.ground_truth.{category}",
                            f"{entry_path} appears in multiple categories",
                        )
                    else:
                        categories[entry_path] = category
                    if entry_path not in changed_set:
                        _fail(
                            errors,
                            f"{path}.ground_truth.{category}",
                            f"{entry_path} is not in fix_pr.changed_files",
                        )
            if (
                ground_truth_size is not None
                and ground_truth_size != len(
                    ground_truth["production_python_files"]
                )
            ):
                _fail(
                    errors,
                    f"{path}.ground_truth_size",
                    "must equal the number of production_python_files",
                )

        if None in (
            issue_id,
            repository_id,
            number,
            title,
            body,
            state,
            base_commit,
            archive_sha256,
            explicit_source_path_mentioned,
            ground_truth_size,
            issue_url,
        ):
            continue
        if cache_keys is None or clean_fix_pr is None or ground_truth is None:
            continue
        if None in (
            clean_fix_pr["number"],
            clean_fix_pr["url"],
            clean_fix_pr["merge_commit"],
            clean_fix_pr["cache_keys"],
        ):
            continue

        expected_archive_key = archive_identity(
            repo["owner"],
            repo["name"],
            base_commit,
        )
        if cache_keys["base_archive"] != expected_archive_key:
            _fail(
                errors,
                f"{path}.cache_keys.base_archive",
                f"must be {expected_archive_key}",
            )

        validated.append({
            "id": issue_id,
            "repository_id": repository_id,
            "number": number,
            "title": title,
            "body": body,
            "url": issue_url,
            "labels": clean_labels,
            "state": state,
            "closed_at": closed_at,
            "base_commit": base_commit,
            "archive_sha256": archive_sha256,
            "explicit_source_path_mentioned": explicit_source_path_mentioned,
            "ground_truth_size": ground_truth_size,
            "cache_keys": cache_keys,
            "fix_pr": clean_fix_pr,
            "ground_truth": ground_truth,
        })

    result["issues"] = validated


def archive_identity(owner: str, repo: str, base_commit: str) -> str:
    return f"{owner.lower()}__{repo.lower()}__{base_commit}"


def validate_dataset(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise DatasetValidationError("dataset: must be a JSON object")

    errors: list[str] = []
    result = copy.deepcopy(data)

    version = _exact_int(
        data.get("schema_version"),
        SCHEMA_VERSION,
        "schema_version",
        errors,
    )
    result["schema_version"] = version

    _validate_method(data, result, errors)
    repo_index = _validate_repositories(data, result, errors)
    _validate_issues(data, result, repo_index, errors)

    if errors:
        raise DatasetValidationError("invalid dataset\n" + "\n".join(errors))

    return result


def load_dataset(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise DatasetValidationError(f"dataset: invalid JSON: {exc}") from exc
    return validate_dataset(raw)


def validate_exclusions(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise DatasetValidationError("exclusions: must be a JSON object")

    errors: list[str] = []
    result = copy.deepcopy(data)
    version = _exact_int(
        data.get("schema_version"),
        EXCLUSIONS_SCHEMA_VERSION,
        "schema_version",
        errors,
    )
    result["schema_version"] = version

    candidates = _list(
        data.get("rejected_candidates"),
        "rejected_candidates",
        errors,
    )
    validated: list[dict[str, Any]] = []
    ids: set[str] = set()
    if candidates is not None:
        for position, raw in enumerate(candidates):
            path = f"rejected_candidates[{position}]"
            entry = _mapping(raw, path, errors)
            if entry is None:
                continue

            entry_id = _string(entry.get("id"), f"{path}.id", errors)
            repository = _string(
                entry.get("repository"),
                f"{path}.repository",
                errors,
            )
            if (
                repository is not None
                and not _REPOSITORY_PATTERN.fullmatch(repository)
            ):
                _fail(
                    errors,
                    f"{path}.repository",
                    "must use owner/name format",
                )
            issue_number = _positive_int(
                entry.get("issue_number"),
                f"{path}.issue_number",
                errors,
            )
            reason = _string(entry.get("reason"), f"{path}.reason", errors)
            evidence_checked_on = _date(
                entry.get("evidence_checked_on"),
                f"{path}.evidence_checked_on",
                errors,
            )
            if (
                evidence_checked_on is None
                and entry.get("evidence_checked_on") is None
            ):
                _fail(
                    errors,
                    f"{path}.evidence_checked_on",
                    "must use YYYY-MM-DD",
                )

            allowed_keys = {
                "id",
                "repository",
                "issue_number",
                "reason",
                "evidence_checked_on",
            }
            forbidden_keys = {"reviewer", "reviewed_at"}
            for key in sorted(entry):
                key_path = f"{path}.{key}"
                if key in forbidden_keys:
                    _fail(errors, key_path, "is forbidden")
                elif key not in allowed_keys:
                    _fail(errors, key_path, "is not allowed")

            if entry_id is not None:
                if entry_id in ids:
                    _fail(errors, f"{path}.id", "is duplicated")
                else:
                    ids.add(entry_id)

            if None in (
                entry_id,
                repository,
                issue_number,
                reason,
                evidence_checked_on,
            ):
                continue

            validated.append({
                "id": entry_id,
                "repository": repository,
                "issue_number": issue_number,
                "reason": reason,
                "evidence_checked_on": evidence_checked_on,
            })

    result["rejected_candidates"] = validated
    if errors:
        raise DatasetValidationError(
            "invalid exclusions\n" + "\n".join(errors)
        )
    return result


def load_exclusions(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise DatasetValidationError(f"exclusions: invalid JSON: {exc}") from exc
    return validate_exclusions(raw)


def iter_issues(
    data: dict[str, Any],
) -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
    repo_index = {
        repo["id"]: repo
        for repo in data["repositories"]
    }
    for issue in data["issues"]:
        repo = repo_index.get(issue["repository_id"])
        if repo is None:
            raise DatasetValidationError(
                f"issues.{issue['id']}: unknown repository_id "
                f"{issue['repository_id']}"
            )
        yield issue, repo
