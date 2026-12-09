from pydantic import BaseModel

from app.services.sparql_loader import SparqlFilterParams, build_sparql_query


class SampleMapping(BaseModel):
    """Parses optional sampling filter parameters and builds the samples SPARQL query."""

    year_min: int | None = None
    year_max: int | None = None
    ecosystem_uri: str | None = None
    material_uri: str | None = None
    orcid: str | None = None
    include_drafts: bool = False
    limit: int | None = None

    @property
    def headers(self) -> list[str]:
        return [
            "np",
            "sample",
            "supersedes",
            "label",
            "created",
            "creator",
            "creator_name",
            "attributed_to",
            "template",
            "timepoint",
            "coordinates",
            "ecosystem",
            "ecosystem_label",
            "material",
            "material_label",
            "sample_id",
            "purpose",
            "purpose_label",
            "relates_to",
            "comment",
        ]

    @property
    def query(self) -> str:
        params = SparqlFilterParams(
            year_min=self.year_min,
            year_max=self.year_max,
            ecosystem_uri=self.ecosystem_uri,
            material_uri=self.material_uri,
            orcid=self.orcid,
            include_drafts=self.include_drafts,
            limit=self.limit,
        )
        return build_sparql_query("samples", params=params)


class DefaultSampleMapping(SampleMapping):
    """Default unrestricted NPs4NPs sampling query configuration."""
