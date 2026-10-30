"""Command-line entry point for rubric-version relevance rescoring."""

import argparse
import logging

from app.relevance_rescore import run_rescore_command


def main() -> None:
    parser = argparse.ArgumentParser(description="Rescore papers with the current relevance rubric.")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--all", action="store_true", help="rescore every outdated paper")
    target.add_argument("--project", type=int, help="rescore outdated papers in one project")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    result = run_rescore_command(None if args.all else args.project)
    print(
        "Relevance rescore: "
        f"total={result['total']} done={result['done']} failed={result['failed']} "
        f"moved_up={result['moved_up']} moved_down={result['moved_down']} "
        f"newly_scored={result['newly_scored']} unchanged={result['unchanged']}"
    )
    if result["failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
