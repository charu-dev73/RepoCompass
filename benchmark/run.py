from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from benchmark.core.report import render_report, write_report
from benchmark.core.runner import run_benchmark


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the offline RepoCompass mapping benchmark.",
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=Path("benchmark/data/dataset.json"),
        help="Path to the benchmark dataset JSON file.",
    )
    parser.add_argument(
        "--cache",
        type=Path,
        default=Path("benchmark/cache"),
        help="Path to the local benchmark cache directory.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional path for the deterministic JSON report.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_benchmark(args.dataset, args.cache)

    if args.output is None:
        sys.stdout.write(render_report(result))
    else:
        write_report(result, args.output)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
