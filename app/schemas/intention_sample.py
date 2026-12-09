from pydantic import BaseModel

from app.services.sparql_loader import SparqlFilterParams, build_sparql_query


class IntentionSample(BaseModel):
    """Builds the sampling intentions SPARQL query from standalone .rq templates."""

    orcid: str | None = None
    include_drafts: bool = False
    limit: int | None = None

    @property
    def headers(self) -> list[str]:
        return [
            "np",
            "intention",
            "supersedes",
            "label",
            "created",
            "creator",
            "creator_name",
            "attributed_to",
            "template",
            "start_time",
            "end_time",
            "geo_id",
            "geo_id_direct",
            "ecosystem",
            "ecosystem_label",
            "material",
            "material_label",
            "purpose",
            "purpose_label",
            "comment",
        ]

    @property
    def query(self) -> str:
        params = SparqlFilterParams(
            orcid=self.orcid,
            include_drafts=self.include_drafts,
            limit=self.limit,
        )
        return build_sparql_query("sampling_intentions", params=params)
