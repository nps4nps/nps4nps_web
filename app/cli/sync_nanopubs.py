from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from app.core.config import settings
from app.services.sparql_loader import (
    ALLOWED_QUERY_NAMES,
    SparqlFilterParams,
    build_sparql_query,
)
from app.services.sync_service import sync_all_nanopubs

_ORDERED_QUERIES = (
    "sampling_intentions",
    "samples",
    "microorganisms",
    "extracts",
    "dereplications",
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sync-nanopubs",
        description=(
            "Synchronize the local SQLite database strictly from NPs4NPs "
            "Nanopublication SPARQL queries."
        ),
    )
    parser.add_argument(
        "--endpoint",
        default=settings.nanopublication_endpoint,
        help=f"SPARQL endpoint URL (default: {settings.nanopublication_endpoint})",
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=settings.db_path,
        help=f"Path to SQLite database (default: {settings.db_path})",
    )
    parser.add_argument(
        "--query",
        choices=["all", *sorted(ALLOWED_QUERY_NAMES)],
        default="all",
        help="Which query to print when using --print-query (default: all)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional SPARQL LIMIT clause for debugging (1-10000)",
    )
    parser.add_argument(
        "--include-drafts",
        action="store_true",
        help="Include DraftNanopub records in addition to published nanopubs",
    )
    parser.add_argument(
        "--print-query",
        action="store_true",
        help="Print the parameterized SPARQL query/queries and exit without running",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Execute live SPARQL queries and report counts without modifying SQLite",
    )
    parser.add_argument(
        "--save-json-dir",
        type=Path,
        default=None,
        help="Optional directory to save raw SPARQL JSON responses",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose debug logging on stderr",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
        stream=sys.stderr,
        force=True,
    )

    params = SparqlFilterParams(
        include_drafts=args.include_drafts,
        limit=args.limit,
    )

    if args.print_query:
        targets = _ORDERED_QUERIES if args.query == "all" else (args.query,)
        for name in targets:
            print(f"# === {name}.rq (endpoint: {args.endpoint}) ===")
            print(build_sparql_query(name, params=params))
        return 0

    report = sync_all_nanopubs(
        db_path=args.db_path,
        endpoint=args.endpoint,
        limit=args.limit,
        include_drafts=args.include_drafts,
        dry_run=args.dry_run,
        save_json_dir=args.save_json_dir,
    )

    summary = {
        "synced_at": report.synced_at,
        "endpoint": report.endpoint,
        "db_path": report.db_path,
        "dry_run": report.dry_run,
        "include_drafts": report.include_drafts,
        "counts": report.counts,
        "diagnostics": report.diagnostics,
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
