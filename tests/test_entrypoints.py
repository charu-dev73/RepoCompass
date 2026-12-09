
from pathlib import Path

import pytest

from engine.entrypoints import (
    _minimal_project_scripts,
    _project_scripts,
    detect_entrypoint_groups,
    detect_entrypoints,
)
from engine.graph import build_dependency_graph
from engine.parse import parse_source


MAIN_GUARD = 'if __name__ == "__main__":\n    main()\n'


def parse_file(path, source=""):
    return parse_source(source, Path(path))


def write_scripts(root, scripts):
    lines = ["[project.scripts]"]

    for name, target in scripts.items():
        lines.append(f'{name} = "{target}"')

    (Path(root) / "pyproject.toml").write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8",
    )


def test_detects_common_entrypoint_names():
    files = [
        parse_file("helper.py"),
        parse_file("app.py"),
        parse_file("main.py"),
        parse_file("cli.py"),
    ]

    assert detect_entrypoints(files) == [
        Path("main.py"),
        Path("cli.py"),
        Path("app.py"),
    ]


def test_detects_main_guard():
    files = [
        parse_file(
            "start.py",
            'if __name__ == "__main__":\n    print("hello")\n',
        ),
        parse_file("helper.py"),
    ]

    assert detect_entrypoints(files) == [Path("start.py")]


def test_package_main_module_is_an_entrypoint():
    files = [
        parse_file("pkg/__init__.py"),
        parse_file("pkg/__main__.py"),
    ]

    graph = build_dependency_graph(files)

    assert detect_entrypoints(files, graph) == [
        Path("pkg/__main__.py")
    ]


def test_imported_library_module_with_main_guard_is_not_an_entrypoint():
    files = [
        parse_file(
            "src/pkg/__init__.py",
            "from . import certs\nfrom . import help\n",
        ),
        parse_file("src/pkg/certs.py", MAIN_GUARD),
        parse_file("src/pkg/help.py", MAIN_GUARD),
    ]

    graph = build_dependency_graph(files)

    assert detect_entrypoints(files, graph) == []


def test_package_utility_with_main_guard_is_not_an_entrypoint():
    files = [
        parse_file("src/pkg/__init__.py"),
        parse_file("src/pkg/help.py", MAIN_GUARD),
        parse_file(
            "tests/test_help.py",
            "from pkg import help\n",
        ),
    ]

    graph = build_dependency_graph(files)

    assert detect_entrypoints(files, graph) == []


def test_library_init_file_is_not_promoted():
    files = [
        parse_file(
            "src/pkg/__init__.py",
            "from .core import run\n",
        ),
        parse_file("src/pkg/core.py", "def run():\n    pass\n"),
    ]

    graph = build_dependency_graph(files)

    assert detect_entrypoints(files, graph) == []


def test_application_main_ranks_above_imported_utility_guard():
    files = [
        parse_file(
            "app/main.py",
            "from . import helpers\n" + MAIN_GUARD,
        ),
        parse_file("app/helpers.py", MAIN_GUARD),
    ]

    graph = build_dependency_graph(files)

    assert detect_entrypoints(files, graph) == [
        Path("app/main.py")
    ]


def test_standalone_script_imported_only_by_tests_remains_an_entrypoint():
    files = [
        parse_file("start.py", MAIN_GUARD),
        parse_file(
            "tests/test_start.py",
            "import start\n",
        ),
    ]

    graph = build_dependency_graph(files)

    assert detect_entrypoints(files, graph) == [
        Path("start.py")
    ]


def test_ignores_files_with_parse_errors():
    info = parse_file("main.py", "def broken(:\n")
    assert info.parse_error is not None

    assert detect_entrypoints([info]) == []


def test_returns_deterministic_order_for_equal_scores():
    files = [
        parse_file("z/main.py"),
        parse_file("a/main.py"),
    ]

    assert detect_entrypoints(files) == [
        Path("a/main.py"),
        Path("z/main.py"),
    ]


def test_no_entrypoints_returns_empty_list():
    files = [parse_file("helper.py")]

    assert detect_entrypoints(files) == []


def test_conventional_app_in_test_fixture_is_secondary():
    fixture = Path("tests/test_apps/cliapp/app.py")
    app = Path("src/flask/app.py")
    files = [parse_file(str(fixture)), parse_file(str(app))]

    groups = detect_entrypoint_groups(files)

    assert groups.primary == [app]
    assert groups.secondary == [fixture]
    assert detect_entrypoints(files) == [app]


def test_runnable_script_in_examples_directory_is_secondary():
    path = Path("examples/run_demo.py")
    files = [parse_file(str(path), MAIN_GUARD)]

    groups = detect_entrypoint_groups(files)

    assert groups.primary == []
    assert groups.secondary == [path]


def test_nested_scripts_directory_is_not_demoted():
    path = Path("src/pkg/scripts/run.py")
    files = [
        parse_file("src/pkg/__init__.py"),
        parse_file(str(path), MAIN_GUARD),
    ]

    groups = detect_entrypoint_groups(files)

    assert groups.primary == [path]
    assert groups.secondary == []


def test_genuine_application_entrypoint_is_primary():
    path = Path("app.py")
    files = [
        parse_file(str(path), MAIN_GUARD),
        parse_file("helpers.py"),
    ]

    groups = detect_entrypoint_groups(files)

    assert groups.primary == [path]
    assert groups.secondary == []


@pytest.mark.parametrize(
    "package_dir",
    [
        "testing_tools",
        "example_helpers",
    ],
)
def test_package_module_with_supporting_substring_remains_primary(
    package_dir,
):
    path = Path(f"src/pkg/{package_dir}/main.py")
    files = [
        parse_file(f"src/pkg/{package_dir}/__init__.py"),
        parse_file(str(path)),
    ]

    groups = detect_entrypoint_groups(files)

    assert groups.primary == [path]
    assert groups.secondary == []


def test_imported_conventional_module_is_not_an_entrypoint():
    files = [
        parse_file("src/pkg/__init__.py", "from . import app\n"),
        parse_file("src/pkg/app.py", "def create_app():\n    pass\n"),
        parse_file("src/start.py", MAIN_GUARD),
    ]

    graph = build_dependency_graph(files)
    groups = detect_entrypoint_groups(files, graph)

    assert groups.primary == [Path("src/start.py")]
    assert Path("src/pkg/app.py") not in groups.primary


def test_imported_package_main_module_remains_an_entrypoint():
    files = [
        parse_file("pkg/__init__.py", "from . import __main__\n"),
        parse_file("pkg/__main__.py", MAIN_GUARD),
    ]

    graph = build_dependency_graph(files)

    assert detect_entrypoints(files, graph) == [Path("pkg/__main__.py")]


def test_reexported_main_guard_module_remains_an_entrypoint():
    files = [
        parse_file("pkg/__init__.py", "from .app import app\n"),
        parse_file("pkg/app.py", "app = object()\n" + MAIN_GUARD),
    ]

    graph = build_dependency_graph(files)

    assert detect_entrypoints(files, graph) == [Path("pkg/app.py")]


def test_actively_used_package_module_without_main_guard_is_primary():
    files = [
        parse_file("pkg/__init__.py", "from .app import app\n"),
        parse_file("pkg/app.py", "app = object()\n"),
        parse_file("pkg/service.py", "from .app import app\n"),
    ]

    graph = build_dependency_graph(files)

    assert detect_entrypoints(files, graph) == [Path("pkg/app.py")]


def test_external_launcher_keeps_conventional_package_module_primary():
    files = [
        parse_file("pkg/__init__.py"),
        parse_file("pkg/app.py", "app = object()\n"),
        parse_file("wsgi.py", "from pkg.app import app\n"),
    ]

    graph = build_dependency_graph(files)
    groups = detect_entrypoint_groups(files, graph)

    assert groups.primary == [Path("pkg/app.py")]
    assert groups.secondary == []


def test_imported_main_guard_module_remains_an_entrypoint():
    files = [
        parse_file("app.py", "app = object()\n" + MAIN_GUARD),
        parse_file("server.py", "from app import app\n"),
    ]

    graph = build_dependency_graph(files)

    assert detect_entrypoints(files, graph) == [Path("app.py")]


def test_reexported_cli_module_remains_an_entrypoint():
    files = [
        parse_file("pkg/__init__.py", "from .cli import main\n"),
        parse_file("pkg/cli.py", "def main():\n    pass\n"),
    ]

    graph = build_dependency_graph(files)

    assert detect_entrypoints(files, graph) == [Path("pkg/cli.py")]


def test_reexported_main_module_remains_an_entrypoint():
    files = [
        parse_file("pkg/__init__.py", "from .main import main\n"),
        parse_file("pkg/main.py", "def main():\n    pass\n"),
    ]

    graph = build_dependency_graph(files)

    assert detect_entrypoints(files, graph) == [Path("pkg/main.py")]


def test_multi_service_reexported_entrypoints_are_preserved():
    files = [
        parse_file(
            "services/api/__init__.py",
            "from .app import app\n",
        ),
        parse_file("services/api/app.py", "app = object()\n"),
        parse_file(
            "services/worker/__init__.py",
            "from .app import app\n",
        ),
        parse_file("services/worker/app.py", "app = object()\n"),
    ]

    graph = build_dependency_graph(files)

    assert detect_entrypoints(files, graph) == [
        Path("services/api/app.py"),
        Path("services/worker/app.py"),
    ]


def test_type_only_importer_does_not_suppress_entrypoint():
    files = [
        parse_file(
            "pkg/service.py",
            "from typing import TYPE_CHECKING\n"
            "if TYPE_CHECKING:\n"
            "    from .app import app\n",
        ),
        parse_file("pkg/app.py", "app = object()\n"),
    ]

    graph = build_dependency_graph(files)

    assert detect_entrypoints(files, graph) == [Path("pkg/app.py")]


def test_only_reexported_app_candidate_is_not_suppressed():
    files = [
        parse_file("pkg/__init__.py", "from .app import app\n"),
        parse_file("pkg/app.py", "app = object()\n"),
    ]

    graph = build_dependency_graph(files)

    assert detect_entrypoints(files, graph) == [Path("pkg/app.py")]


def test_declared_console_script_is_primary(tmp_path):
    write_scripts(tmp_path, {"mycli": "pkg.cli:main"})
    files = [
        parse_file("pkg/__init__.py"),
        parse_file("pkg/cli.py", "def main():\n    pass\n"),
    ]

    groups = detect_entrypoint_groups(files, root=tmp_path)

    assert groups.primary == [Path("pkg/cli.py")]
    assert groups.secondary == []


def test_console_script_reexported_through_package_init(tmp_path):
    write_scripts(tmp_path, {"mycli": "pkg:main"})
    files = [
        parse_file("pkg/__init__.py", "from ._main import main\n"),
        parse_file("pkg/_main.py", "def main():\n    pass\n"),
    ]

    graph = build_dependency_graph(files)
    groups = detect_entrypoint_groups(files, graph, root=tmp_path)

    assert groups.primary == [Path("pkg/_main.py")]


def test_console_script_package_core_app_is_not_primary(tmp_path):
    write_scripts(tmp_path, {"flask": "flask.cli:main"})
    app = Path("src/flask/app.py")
    cli = Path("src/flask/cli.py")
    files = [
        parse_file("src/flask/__init__.py", "from .app import Flask\n"),
        parse_file(
            "src/flask/__main__.py",
            "from .cli import main\n\nmain()\n",
        ),
        parse_file(str(cli), "def main():\n    pass\n"),
        parse_file(str(app), "class Flask:\n    pass\n"),
    ]

    graph = build_dependency_graph(files)
    groups = detect_entrypoint_groups(files, graph, root=tmp_path)

    assert groups.primary == [
        Path("src/flask/__main__.py"),
        cli,
    ]
    assert app not in groups.primary


def test_multiple_console_scripts_keep_targets_and_suppress_core_app(
    tmp_path,
):
    write_scripts(
        tmp_path,
        {
            "pkg": "pkg.cli:main",
            "pkg-tool": "pkg.tool:main",
        },
    )
    app = Path("src/pkg/app.py")
    cli = Path("src/pkg/cli.py")
    tool = Path("src/pkg/tool.py")
    files = [
        parse_file("src/pkg/__init__.py", "from .app import app\n"),
        parse_file(str(app), "app = object()\n"),
        parse_file(
            str(cli),
            "from .app import app\n\ndef main():\n    pass\n",
        ),
        parse_file(str(tool), "def main():\n    pass\n"),
    ]

    graph = build_dependency_graph(files)
    groups = detect_entrypoint_groups(files, graph, root=tmp_path)

    assert groups.primary == [cli, tool]
    assert app not in groups.primary


def test_multiple_console_scripts_can_target_app_module(tmp_path):
    write_scripts(
        tmp_path,
        {
            "pkg": "pkg.cli:main",
            "app": "pkg.app:app",
        },
    )
    app = Path("src/pkg/app.py")
    cli = Path("src/pkg/cli.py")
    files = [
        parse_file("src/pkg/__init__.py", "from .app import app\n"),
        parse_file(str(app), "app = object()\n"),
        parse_file(
            str(cli),
            "from .app import app\n\ndef main():\n    pass\n",
        ),
    ]

    graph = build_dependency_graph(files)
    groups = detect_entrypoint_groups(files, graph, root=tmp_path)

    assert groups.primary == [app, cli]


def test_package_app_without_console_metadata_remains_primary():
    app = Path("src/pkg/app.py")
    files = [
        parse_file("src/pkg/__init__.py", "from .app import app\n"),
        parse_file(str(app), "app = object()\n"),
        parse_file("src/pkg/service.py", "from .app import app\n"),
    ]

    graph = build_dependency_graph(files)
    groups = detect_entrypoint_groups(files, graph)

    assert groups.primary == [app]


def test_declared_console_script_app_target_remains_primary(tmp_path):
    write_scripts(tmp_path, {"pkg": "pkg.app:main"})
    app = Path("src/pkg/app.py")
    files = [
        parse_file("src/pkg/__init__.py", "from .app import main\n"),
        parse_file(str(app), "def main():\n    pass\n"),
    ]

    graph = build_dependency_graph(files)
    groups = detect_entrypoint_groups(files, graph, root=tmp_path)

    assert groups.primary == [app]


def test_console_metadata_does_not_suppress_unrelated_package_app(
    tmp_path,
):
    write_scripts(tmp_path, {"other": "other.cli:main"})
    app = Path("src/pkg/app.py")
    files = [
        parse_file("src/other/__init__.py"),
        parse_file("src/other/cli.py", "def main():\n    pass\n"),
        parse_file("src/pkg/__init__.py", "from .app import app\n"),
        parse_file(str(app), "app = object()\n"),
        parse_file("src/pkg/service.py", "from .app import app\n"),
    ]

    graph = build_dependency_graph(files)
    groups = detect_entrypoint_groups(files, graph, root=tmp_path)

    assert app in groups.primary
    assert Path("src/other/cli.py") in groups.primary


def test_project_scripts_uses_fallback_when_tomllib_unavailable(
    tmp_path,
    monkeypatch,
):
    (tmp_path / "pyproject.toml").write_text(
        "[project]\n"
        'name = "example"\n'
        "\n"
        "[project.scripts]\n"
        'example = "example.cli:main"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("engine.entrypoints.tomllib", None)

    assert _project_scripts(tmp_path) == {
        "example": "example.cli:main",
    }


def test_minimal_project_scripts_fallback_parses_project_scripts():
    text = (
        "[project]\n"
        'name = "example"\n'
        "\n"
        "[project.scripts]\n"
        'example = "example.cli:main"\n'
    )

    assert _minimal_project_scripts(text) == {
        "example": "example.cli:main",
    }


def test_malformed_console_script_metadata_is_ignored(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        "[project.scripts\nmycli = 'pkg.tool:main'\n",
        encoding="utf-8",
    )
    files = [
        parse_file("pkg/__init__.py"),
        parse_file("pkg/tool.py", "def main():\n    pass\n"),
    ]

    assert detect_entrypoints(files, root=tmp_path) == []


def test_nested_core_app_imported_by_parent_package_is_not_entrypoint():
    files = [
        parse_file("src/pkg/__init__.py", "from .feature import app\n"),
        parse_file("src/pkg/__main__.py", MAIN_GUARD),
        parse_file(
            "src/pkg/feature/app.py",
            "class App:\n    pass\n",
        ),
    ]

    graph = build_dependency_graph(files)

    assert detect_entrypoints(files, graph) == [
        Path("src/pkg/__main__.py")
    ]
