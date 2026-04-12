from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from nlpbacktest.politician_api import load_politician_tracker_trades
from nlpbacktest.politician_import import import_politician_csv, write_imported_politician_csv


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Normalize exported politician trade disclosures into the backtester CSV format")
    parser.add_argument("input", nargs="?", help="Path to the raw disclosure CSV export")
    parser.add_argument(
        "--output",
        default="data/politician_trades.csv",
        help="Normalized output CSV path",
    )
    parser.add_argument(
        "--source-label",
        help="Optional source label stored with each normalized row",
    )
    parser.add_argument(
        "--format",
        choices=["generic", "house", "senate"],
        default="generic",
        help="Use source-specific column mapping for a known export format",
    )
    parser.add_argument(
        "--provider",
        choices=["csv", "politiciantradetracker"],
        default="csv",
        help="Import from a local CSV or sync public trade data from the Politician Trade Tracker API",
    )
    parser.add_argument(
        "--endpoint",
        choices=["latest", "profile", "chamber", "party", "sector", "asset", "state", "committee"],
        default="latest",
        help="Politician Trade Tracker endpoint to sync when --provider politiciantradetracker is used",
    )
    parser.add_argument(
        "--query-value",
        help="Value for the selected endpoint, for example Senate, Democrat, Technology, or Intelligence",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.provider == "politiciantradetracker":
        items = load_politician_tracker_trades(
            endpoint=args.endpoint,
            value=args.query_value,
        )
        write_imported_politician_csv(items, args.output)
    else:
        if not args.input:
            raise SystemExit("Provide an input CSV path or use --provider politiciantradetracker")
        items = import_politician_csv(
            args.input,
            output_path=args.output,
            source_label=args.source_label,
            source_format=args.format,
        )
    print(f"Imported {len(items)} disclosure rows")
    print(f"Output: {args.output}")


if __name__ == "__main__":
    main()
