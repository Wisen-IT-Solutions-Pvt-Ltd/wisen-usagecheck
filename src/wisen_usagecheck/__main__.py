"""Command line: ``wisen-usagecheck validate --provider openai --file usage.json``."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

from .core import validate_usage

EXIT_CODES = {"VALID": 0, "WARNING": 0, "INVALID": 1, "UNSUPPORTED": 1, "INCOMPLETE": 3}


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line and return its exit code."""
    parser = argparse.ArgumentParser(
        prog="wisen-usagecheck", description="Validate AI token usage with confidence."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser(
        "validate",
        help="check a JSON file holding one usage object",
        epilog="Exit codes: 0 valid or warning, 1 invalid or unsupported, "
        "2 bad arguments or unreadable file, 3 incomplete.",
    )
    validate.add_argument("--provider", required=True, choices=("openai", "anthropic"))
    validate.add_argument("--file", required=True, help="path to the JSON file")
    validate.add_argument("--json", action="store_true", help="print the full report as JSON")
    args = parser.parse_args(argv)

    try:
        with open(args.file, encoding="utf-8-sig") as file:
            usage = json.load(file)
    except (OSError, ValueError, RecursionError) as error:
        # JSON errors give positions only, so no file content is printed.
        reason = "the file is not UTF-8 text" if isinstance(error, UnicodeError) else error
        print(f"wisen-usagecheck: cannot read the file: {reason}", file=sys.stderr)
        return 2
    if not isinstance(usage, dict):
        print("wisen-usagecheck: the file must hold one JSON object", file=sys.stderr)
        return 2

    report = validate_usage(usage, args.provider)
    if args.json:
        print(report.to_json())
    else:
        print(f"{report.status}: {report.summary}")
        for issue in report.issues:
            print(f"  [{issue.severity}] {issue.code}: {issue.message}")
    return EXIT_CODES[report.status]


if __name__ == "__main__":
    sys.exit(main())
