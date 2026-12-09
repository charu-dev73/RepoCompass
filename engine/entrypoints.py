
"""Detect likely Python application entry points."""

from dataclasses import dataclass, field
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    tomllib = None

from engine.graph import DependencyGraph
from engine.parse import FileInfo
from engine.resolve import (
    build_module_map,
    build_path_module_index,
    resolve_absolute_import,
    resolve_relative_import,
)


ENTRYPOINT_NAMES = {
    "main.py": 100,
    "__main__.py": 100,
    "cli.py": 90,
    "app.py": 80,
    "run.py": 80,
    "manage.py": 80,
}

SUPPORTING_DIRECTORY_NAMES = {
    "test",
    "tests",
    "testing",
    "fixtures",
    "example",
    "examples",
    "sample",
    "samples",
    "demo",
    "demos",
    "docs",
    "doc",
    "documentation",
    "benchmark",
    "benchmarks",
    "bench",
    "tutorial",
    "tutorials",
}

AUXILIARY_TOP_LEVEL_DIRECTORY_NAMES = {
    "action",
    "extras",
    "packaging",
    "profiling",
    "scripts",
}

# A main guard alone is weaker evidence than a conventional entry-point name.
# It usually marks a script that can be run directly, but library modules also
# use it to support direct execution.
STANDALONE_MAIN_GUARD_SCORE = 60
CONSOLE_SCRIPT_SCORE = 95


@dataclass
class EntrypointGroups:
    primary: list[Path] = field(default_factory=list)
    secondary: list[Path] = field(default_factory=list)


def _is_test_path(path: Path) -> bool:
    """Return True when a path looks like part of a test suite."""
    parts = {part.lower() for part in path.parts}
    name = path.name.lower()

    return (
        "tests" in parts
        or name.startswith("test_")
        or name.endswith("_test.py")
    )


def _is_supporting_path(path: Path) -> bool:
    """Return True for runnable files in test or example-style directories."""
    if _is_test_path(path):
        return True

    path = Path(path)

    if (
        len(path.parts) > 1
        and path.parts[0].lower() in AUXILIARY_TOP_LEVEL_DIRECTORY_NAMES
    ):
        return True

    return any(
        part.lower() in SUPPORTING_DIRECTORY_NAMES
        for part in path.parts[:-1]
    )


def _is_dotted_identifier(value: str) -> bool:
    parts = value.split(".")
    return bool(parts) and all(part.isidentifier() for part in parts)


def _strip_quoted_value(value: str) -> str | None:
    value = value.strip()

    if len(value) < 2 or value[0] not in {"'", '"'}:
        return None

    if value[-1] != value[0]:
        return None

    return value[1:-1]


def _minimal_project_scripts(text: str) -> dict[str, str]:
    scripts: dict[str, str] = {}
    in_scripts = False

    for raw_line in text.splitlines():
        line = raw_line.strip()

        if not line or line.startswith("#"):
            continue

        if line.startswith("["):
            in_scripts = line == "[project.scripts]"
            continue

        if not in_scripts:
            continue

        key, separator, value = line.partition("=")

        if not separator:
            continue

        key = key.strip().strip("'\"").strip()
        target = _strip_quoted_value(value)

        if key and target:
            scripts[key] = target

    return scripts


def _project_scripts(root: Path | None) -> dict[str, str]:
    if root is None:
        return {}

    pyproject = Path(root) / "pyproject.toml"

    if not pyproject.is_file():
        return {}

    try:
        text = pyproject.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {}

    if tomllib is None:
        return _minimal_project_scripts(text)

    try:
        data = tomllib.loads(text)
    except ValueError:
        return {}

    project = data.get("project")
    scripts = project.get("scripts") if isinstance(project, dict) else None

    if not isinstance(scripts, dict):
        return {}

    return {
        str(name): target
        for name, target in scripts.items()
        if isinstance(target, str)
    }


def _parse_console_target(target: str) -> tuple[str, str | None] | None:
    target = target.strip()

    if not target:
        return None

    target = target.split("[", 1)[0].strip()
    module, separator, attribute = target.partition(":")
    module = module.strip()
    attribute = attribute.strip() if separator else None

    if not _is_dotted_identifier(module):
        return None

    if attribute is not None and not _is_dotted_identifier(attribute):
        return None

    return module, attribute


def _resolve_console_script_path(
    target: str,
    module_map: dict[str, Path],
    path_to_names: dict[Path, list[str]],
    valid_infos: dict[Path, FileInfo],
) -> Path | None:
    parsed = _parse_console_target(target)

    if parsed is None:
        return None

    module, attribute = parsed
    path = module_map.get(module)

    if path is None:
        return None

    path = Path(path)

    if attribute is None or path.name != "__init__.py":
        return path

    info = valid_infos.get(path)

    if info is None:
        return path

    for record in info.imports:
        if attribute not in record.names and "*" not in record.names:
            continue

        if record.level > 0:
            resolved = resolve_relative_import(
                record,
                path,
                module_map,
                path_to_names,
            )
        else:
            resolved = resolve_absolute_import(record, module_map)

        for candidate in resolved:
            candidate = Path(candidate)
            candidate_info = valid_infos.get(candidate)

            if candidate_info is None:
                continue

            if (
                attribute in candidate_info.functions
                or attribute in candidate_info.classes
            ):
                return candidate

    return path


def _declared_console_script_paths(
    valid_infos: dict[Path, FileInfo],
    root: Path | None,
) -> set[Path]:
    scripts = _project_scripts(root)

    if not scripts:
        return set()

    module_map = build_module_map(list(valid_infos))
    path_to_names = build_path_module_index(module_map)
    paths: set[Path] = set()

    for target in scripts.values():
        path = _resolve_console_script_path(
            target,
            module_map,
            path_to_names,
            valid_infos,
        )

        if path is not None:
            paths.add(path)

    return paths


def _has_package_ancestor(
    path: Path,
    package_dirs: set[Path],
) -> bool:
    return any(parent in package_dirs for parent in path.parents)


def _has_nested_package_importer(
    path: Path,
    graph: DependencyGraph | None,
    package_dirs: set[Path],
) -> bool:
    if graph is None:
        return False

    return any(
        not _is_test_path(Path(importer))
        and Path(importer).parent != path.parent
        and Path(importer).parent in package_dirs
        and Path(importer).parent in path.parents
        for importer in graph.importers_of.get(path, set())
    )


def _is_nested_core_app(
    info: FileInfo,
    path: Path,
    graph: DependencyGraph | None,
    package_dirs: set[Path],
) -> bool:
    return (
        path.name.lower() == "app.py"
        and not info.has_main_guard
        and _has_package_ancestor(path, package_dirs)
        and _has_nested_package_importer(path, graph, package_dirs)
    )


def _has_console_script_importer(
    path: Path,
    graph: DependencyGraph | None,
    console_script_paths: set[Path],
) -> bool:
    if graph is None:
        return False

    return any(
        Path(importer) in console_script_paths
        for importer in graph.importers_of.get(path, set())
    )


def _is_console_associated_core_app(
    info: FileInfo,
    path: Path,
    graph: DependencyGraph | None,
    console_script_paths: set[Path],
) -> bool:
    if (
        path.name.lower() != "app.py"
        or info.has_main_guard
        or path in console_script_paths
    ):
        return False

    if not any(
        script.parent == path.parent
        for script in console_script_paths
    ):
        return False

    return (
        _has_same_package_init_importer(path, graph)
        or _has_console_script_importer(
            path,
            graph,
            console_script_paths,
        )
    )


def _sorted_paths(scores: dict[Path, int]) -> list[Path]:
    return sorted(scores, key=lambda path: (-scores[path], str(path)))


def _imported_by_source(
    path: Path,
    graph: DependencyGraph | None,
) -> bool:
    """True when a non-test module imports this file."""
    if graph is None:
        return False

    return any(
        not _is_test_path(Path(importer))
        for importer in graph.importers_of.get(path, set())
    )


def _package_directories(files: list[FileInfo]) -> set[Path]:
    """Return directories that are Python packages."""
    return {
        Path(info.path).parent
        for info in files
        if Path(info.path).name == "__init__.py"
    }


def _has_substantive_source_importer(
    path: Path,
    graph: DependencyGraph | None,
) -> bool:
    if graph is None:
        return False

    return any(
        not _is_test_path(Path(importer))
        and Path(importer).name != "__init__.py"
        for importer in graph.importers_of.get(path, set())
    )


def _has_same_package_init_importer(
    path: Path,
    graph: DependencyGraph | None,
) -> bool:
    if graph is None:
        return False

    return any(
        Path(importer).name == "__init__.py"
        and Path(importer).parent == path.parent
        for importer in graph.importers_of.get(path, set())
    )


def _is_reexport_only_app(
    info: FileInfo,
    path: Path,
    graph: DependencyGraph | None,
) -> bool:
    return (
        path.name.lower() == "app.py"
        and not info.has_main_guard
        and _imported_by_source(path, graph)
        and not _has_substantive_source_importer(path, graph)
        and _has_same_package_init_importer(path, graph)
    )


def _score_entrypoint(
    info: FileInfo,
    path: Path,
    graph: DependencyGraph | None,
    package_dirs: set[Path],
) -> int:
    score = ENTRYPOINT_NAMES.get(path.name.lower(), 0)

    if not info.has_main_guard:
        return score

    if score > 0:
        # Conventional entry-point names keep their existing priority.
        return score

    # A non-conventional module inside a package is usually a library utility
    # that supports direct execution, not the application's entry point.
    if path.parent in package_dirs:
        return 0

    # An imported module with a main guard is also likely a utility.
    if _imported_by_source(path, graph):
        return 0

    return STANDALONE_MAIN_GUARD_SCORE


def detect_entrypoint_groups(
    files: list[FileInfo],
    graph: DependencyGraph | None = None,
    *,
    root: Path | None = None,
) -> EntrypointGroups:
    """Return primary and secondary entry-point files in priority order."""
    primary_scores: dict[Path, int] = {}
    secondary_scores: dict[Path, int] = {}
    package_dirs = _package_directories(files)
    valid_infos = {
        Path(info.path): info
        for info in files
        if info.parse_error is None
    }

    for info in files:
        path = Path(info.path)

        # Files with syntax or read errors cannot provide reliable evidence.
        if info.parse_error is not None:
            continue

        score = _score_entrypoint(
            info,
            path,
            graph,
            package_dirs,
        )

        if score <= 0:
            continue

        if _is_supporting_path(path):
            secondary_scores[path] = score
        else:
            primary_scores[path] = score

    console_script_paths = _declared_console_script_paths(
        valid_infos,
        root,
    )

    for path in console_script_paths:
        if path not in valid_infos:
            continue

        if _is_supporting_path(path):
            secondary_scores[path] = max(
                secondary_scores.get(path, 0),
                CONSOLE_SCRIPT_SCORE,
            )
        else:
            primary_scores[path] = max(
                primary_scores.get(path, 0),
                CONSOLE_SCRIPT_SCORE,
            )

    reexport_suppressed = {
        path
        for path in primary_scores
        if path not in console_script_paths
        and _is_reexport_only_app(valid_infos[path], path, graph)
    }

    if reexport_suppressed and (
        len(reexport_suppressed) == len(primary_scores)
        or len({path.parent for path in reexport_suppressed}) > 1
    ):
        reexport_suppressed = set()

    nested_suppressed = {
        path
        for path in primary_scores
        if path not in console_script_paths
        and _is_nested_core_app(
            valid_infos[path],
            path,
            graph,
            package_dirs,
        )
    }

    console_associated_suppressed = {
        path
        for path in primary_scores
        if _is_console_associated_core_app(
            valid_infos[path],
            path,
            graph,
            console_script_paths,
        )
    }

    for path in (
        reexport_suppressed
        | nested_suppressed
        | console_associated_suppressed
    ):
        primary_scores.pop(path, None)

    return EntrypointGroups(
        primary=_sorted_paths(primary_scores),
        secondary=_sorted_paths(secondary_scores),
    )


def detect_entrypoints(
    files: list[FileInfo],
    graph: DependencyGraph | None = None,
    *,
    root: Path | None = None,
) -> list[Path]:
    """Return primary entry-point files in priority order."""
    return detect_entrypoint_groups(files, graph, root=root).primary
