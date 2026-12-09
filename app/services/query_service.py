from typing import Any

from SPARQLWrapper import JSON, POST, SPARQLWrapper

from app.core.config import settings


def nanopub_query(
    query: str,
    *,
    endpoint: str | None = None,
    timeout: int | None = None,
) -> dict[str, Any]:
    """Perform a read-only SPARQL SELECT query against a nanopublication endpoint."""
    target = endpoint or settings.nanopublication_endpoint
    sparql = SPARQLWrapper(target)
    sparql.setQuery(query)
    sparql.setMethod(POST)
    sparql.setReturnFormat(JSON)
    sparql.setTimeout(timeout or settings.request_timeout)

    return sparql.query().convert()
