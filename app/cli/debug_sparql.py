from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from app.core.config import settings
from app.services.query_service import nanopub_query
from app.services.sparql_loader import (
    ALLOWED_QUERY_NAMES,
    SparqlFilterParams,
    build_sparql_query,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="debug-sparql",
        description=(
            "Inspect, parameterize, and test individual NPs4NPs .rq SPARQL queries "
            "directly against a Nanopub SPARQL endpoint."
        ),
    )
    parser.add_argument(
        "query_name",
        nargs="?",
        choices=sorted(ALLOWED_QUERY_NAMES),
        default="samples",
        help="SPARQL template name from sparql/<name>.rq (default: samples)",
    )
    parser.add_argument(
        "--endpoint",
        default=settings.nanopublication_endpoint,
        help=f"SPARQL endpoint URL (default: {settings.nanopublication_endpoint})",
    )
    parser.add_argument(
        "--year-min",
        type=int,
        default=None,
        help="Filter minimum year",
    )
    parser.add_argument(
        "--year-max",
        type=int,
        default=None,
        help="Filter maximum year",
    )
    parser.add_argument(
        "--ecosystem",
        default=None,
        help="Filter by exact ecosystem ontology IRI",
    )
    parser.add_argument(
        "--material",
        default=None,
        help="Filter by exact sample material ontology IRI",
    )
    parser.add_argument(
        "--orcid",
        default=None,
        help="Filter by contributor ORCID (bare or https://orcid.org/...)",
    )
    parser.add_argument(
        "--taxon",
        default=None,
        help="Filter microorganisms or dereplications by exact taxon IRI",
    )
    parser.add_argument(
        "--compound",
        default=None,
        help="Filter dereplications by exact compound IRI",
    )
    parser.add_argument(
        "--search",
        default=None,
        help="Case-insensitive text filter across label and comment",
    )
    parser.add_argument(
        "--include-drafts",
        action="store_true",
        help="Include DraftNanopub records",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Limit returned SPARQL rows (1-10000)",
    )
    parser.add_argument(
        "--print-query",
        action="store_true",
        help="Print the rendered SPARQL query to stdout and exit without querying",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print query and endpoint configuration without running network request",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional path to write full SPARQL JSON response",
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
        year_min=args.year_min,
        year_max=args.year_max,
        ecosystem_uri=args.ecosystem,
        material_uri=args.material,
        orcid=args.orcid,
        taxon_uri=args.taxon,
        compound_uri=args.compound,
        search=args.search,
        include_drafts=args.include_drafts,
        limit=args.limit,
    )
    rendered = build_sparql_query(args.query_name, params=params)

    if args.print_query:
        print(rendered)
        return 0

    if args.dry_run:
        print(
            json.dumps(
                {
                    "dry_run": True,
                    "query_name": args.query_name,
                    "endpoint": args.endpoint,
                    "query": rendered,
                },
                indent=2,
            )
        )
        return 0

    logging.info("Querying %s with %s.rq", args.endpoint, args.query_name)
    result = nanopub_query(rendered, endpoint=args.endpoint)
    bindings = result.get("results", {}).get("bindings", [])
    distinct_nps = len(
        {b["np"]["value"] for b in bindings if isinstance(b.get("np"), dict)}
    )

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")

    summary = {
        "endpoint": args.endpoint,
        "query_name": args.query_name,
        "row_count": len(bindings),
        "distinct_nanopubs": distinct_nps,
        "preview": [
            {k: v.get("value") for k, v in row.items()} for row in bindings[:5]
        ],
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
