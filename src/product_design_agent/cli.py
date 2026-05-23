from __future__ import annotations

import argparse
from pathlib import Path

from .agent import ProductDesignAgent


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run a recoverable product design agent.")
    parser.add_argument("goal", help="Product design goal to execute.")
    parser.add_argument("--workspace", default="runs", help="Directory used for run state and traces.")
    parser.add_argument("--run-id", help="Explicit run id for reproducible or resumable execution.")
    parser.add_argument("--resume", action="store_true", help="Resume an existing run from state.json.")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    run = ProductDesignAgent(workspace=Path(args.workspace)).run(
        args.goal,
        run_id=args.run_id,
        resume=args.resume,
    )
    print(f"run_id={run.run_id}")
    print(f"state={run.run_dir / 'state.json'}")
    print(f"trace={run.run_dir / 'trace.jsonl'}")
    print(f"final={run.final_path}")


if __name__ == "__main__":
    main()

