from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sync_metadata (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    synced_at TEXT NOT NULL,
    endpoint TEXT NOT NULL,
    include_drafts INTEGER NOT NULL DEFAULT 0,
    counts_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sampling_intentions (
    nanopub_uri TEXT PRIMARY KEY,
    entity_uri TEXT,
    supersedes_uris TEXT NOT NULL DEFAULT '[]',
    label TEXT,
    created_at TEXT,
    creator_orcid TEXT,
    creator_orcid_uri TEXT,
    creator_name TEXT,
    template_uri TEXT,
    start_date TEXT,
    end_date TEXT,
    geo_id TEXT,
    geo_url TEXT,
    ecosystem_uri TEXT,
    ecosystem_label TEXT,
    material_uris_json TEXT NOT NULL DEFAULT '[]',
    purpose_uris_json TEXT NOT NULL DEFAULT '[]',
    comment TEXT
);

CREATE TABLE IF NOT EXISTS samples (
    nanopub_uri TEXT PRIMARY KEY,
    entity_uri TEXT,
    supersedes_uris TEXT NOT NULL DEFAULT '[]',
    label TEXT,
    sample_id TEXT,
    created_at TEXT,
    timepoint TEXT,
    sample_year INTEGER,
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    altitude REAL,
    coordinates_raw TEXT NOT NULL,
    ecosystem_uri TEXT,
    ecosystem_label TEXT,
    ecosystem_description TEXT,
    material_uri TEXT,
    material_label TEXT,
    material_description TEXT,
    purpose_uri TEXT,
    purpose_label TEXT,
    intention_ref_uri TEXT,
    resolved_intention_np TEXT,
    creator_orcid TEXT,
    creator_orcid_uri TEXT,
    creator_name TEXT,
    template_uri TEXT,
    comment TEXT
);

CREATE INDEX IF NOT EXISTS idx_samples_eco ON samples(ecosystem_uri);
CREATE INDEX IF NOT EXISTS idx_samples_year ON samples(sample_year);
CREATE INDEX IF NOT EXISTS idx_samples_orcid ON samples(creator_orcid);
CREATE INDEX IF NOT EXISTS idx_samples_intention ON samples(resolved_intention_np);

CREATE TABLE IF NOT EXISTS microorganisms (
    nanopub_uri TEXT PRIMARY KEY,
    entity_uri TEXT,
    supersedes_uris TEXT NOT NULL DEFAULT '[]',
    label TEXT,
    strain_id TEXT,
    created_at TEXT,
    taxon_uri TEXT,
    taxon_label TEXT,
    collection_uri TEXT,
    source_ref_uri TEXT,
    resolved_sample_np TEXT,
    sequences_json TEXT NOT NULL DEFAULT '[]',
    cultivation_temp TEXT,
    cultivation_medium TEXT,
    creator_orcid TEXT,
    creator_orcid_uri TEXT,
    creator_name TEXT,
    template_uri TEXT,
    comment TEXT
);

CREATE INDEX IF NOT EXISTS idx_microorganisms_sample ON microorganisms(resolved_sample_np);
CREATE INDEX IF NOT EXISTS idx_microorganisms_taxon ON microorganisms(taxon_uri);

CREATE TABLE IF NOT EXISTS extracts (
    nanopub_uri TEXT PRIMARY KEY,
    entity_uri TEXT,
    supersedes_uris TEXT NOT NULL DEFAULT '[]',
    label TEXT,
    extract_id TEXT,
    created_at TEXT,
    extract_type_uri TEXT,
    extract_type_label TEXT,
    assay_target_uri TEXT,
    assay_target_label TEXT,
    protocol_uri TEXT,
    storage_uri TEXT,
    storage_label TEXT,
    source_ref_uri TEXT,
    resolved_parent_kind TEXT,
    resolved_parent_np TEXT,
    creator_orcid TEXT,
    creator_orcid_uri TEXT,
    creator_name TEXT,
    template_uri TEXT,
    comment TEXT
);

CREATE INDEX IF NOT EXISTS idx_extracts_parent ON extracts(resolved_parent_np);

CREATE TABLE IF NOT EXISTS dereplications (
    nanopub_uri TEXT PRIMARY KEY,
    entity_uri TEXT,
    supersedes_uris TEXT NOT NULL DEFAULT '[]',
    label TEXT,
    created_at TEXT,
    compound_iri TEXT,
    compound_label TEXT,
    compound_display_name TEXT,
    compound_description TEXT,
    chebi_id TEXT,
    wikidata_id TEXT,
    pubchem_url TEXT,
    pubchem_cid TEXT,
    structure_image_url TEXT,
    taxon_uri TEXT,
    taxon_label TEXT,
    source_type_uri TEXT,
    source_type_label TEXT,
    msi_level TEXT,
    evidences_json TEXT NOT NULL DEFAULT '[]',
    source_refs_json TEXT NOT NULL DEFAULT '[]',
    reference_doi TEXT,
    creator_orcid TEXT,
    creator_orcid_uri TEXT,
    creator_name TEXT,
    template_uri TEXT,
    comment TEXT
);

CREATE INDEX IF NOT EXISTS idx_derep_compound ON dereplications(compound_iri);
CREATE INDEX IF NOT EXISTS idx_derep_taxon ON dereplications(taxon_uri);
"""


def _decode_json_fields(
    row: sqlite3.Row,
    json_fields: tuple[str, ...],
) -> dict[str, Any]:
    item = dict(row)
    for field in json_fields:
        raw_val = item.get(field)
        try:
            item[field] = json.loads(raw_val) if raw_val else []
        except json.JSONDecodeError:
            item[field] = []
    return item


class NanopubStore:
    """SQLite persistence layer populated strictly from Nanopublication SPARQL data."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def initialize(self) -> None:
        """Create tables and indexes if they do not exist."""
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)

    def has_data(self) -> bool:
        """Return True if the SQLite database exists and has been synced at least once."""
        if not self.db_path.exists():
            return False
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)
            row = conn.execute(
                "SELECT synced_at FROM sync_metadata WHERE id = 1"
            ).fetchone()
            return row is not None

    def replace_all(
        self,
        *,
        synced_at: str,
        endpoint: str,
        include_drafts: bool,
        counts: dict[str, Any],
        intentions: list[dict[str, Any]],
        samples: list[dict[str, Any]],
        microorganisms: list[dict[str, Any]],
        extracts: list[dict[str, Any]],
        dereplications: list[dict[str, Any]],
    ) -> None:
        """Atomically replace all nanopublication tables in a single transaction."""
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)
            conn.execute("DELETE FROM sampling_intentions")
            conn.execute("DELETE FROM samples")
            conn.execute("DELETE FROM microorganisms")
            conn.execute("DELETE FROM extracts")
            conn.execute("DELETE FROM dereplications")
            conn.execute("DELETE FROM sync_metadata")

            conn.execute(
                """
                INSERT INTO sync_metadata (id, synced_at, endpoint, include_drafts, counts_json)
                VALUES (1, ?, ?, ?, ?)
                """,
                (
                    synced_at,
                    endpoint,
                    1 if include_drafts else 0,
                    json.dumps(counts),
                ),
            )

            conn.executemany(
                """
                INSERT INTO sampling_intentions (
                    nanopub_uri, entity_uri, supersedes_uris, label, created_at,
                    creator_orcid, creator_orcid_uri, creator_name, template_uri,
                    start_date, end_date, geo_id, geo_url, ecosystem_uri,
                    ecosystem_label, material_uris_json, purpose_uris_json, comment
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        r["nanopub_uri"],
                        r.get("entity_uri"),
                        json.dumps(r.get("supersedes_uris", [])),
                        r.get("label"),
                        r.get("created_at"),
                        r.get("creator_orcid"),
                        r.get("creator_orcid_uri"),
                        r.get("creator_name"),
                        r.get("template_uri"),
                        r.get("start_date"),
                        r.get("end_date"),
                        r.get("geo_id"),
                        r.get("geo_url"),
                        r.get("ecosystem_uri"),
                        r.get("ecosystem_label"),
                        json.dumps(r.get("materials", [])),
                        json.dumps(r.get("purposes", [])),
                        r.get("comment"),
                    )
                    for r in intentions
                ],
            )

            conn.executemany(
                """
                INSERT INTO samples (
                    nanopub_uri, entity_uri, supersedes_uris, label, sample_id,
                    created_at, timepoint, sample_year, lat, lng, altitude,
                    coordinates_raw, ecosystem_uri, ecosystem_label,
                    ecosystem_description, material_uri, material_label,
                    material_description, purpose_uri, purpose_label,
                    intention_ref_uri, resolved_intention_np, creator_orcid,
                    creator_orcid_uri, creator_name, template_uri, comment
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                [
                    (
                        r["nanopub_uri"],
                        r.get("entity_uri"),
                        json.dumps(r.get("supersedes_uris", [])),
                        r.get("label"),
                        r.get("sample_id"),
                        r.get("created_at"),
                        r.get("timepoint"),
                        r.get("sample_year"),
                        r["lat"],
                        r["lng"],
                        r.get("altitude"),
                        r["coordinates_raw"],
                        r.get("ecosystem_uri"),
                        r.get("ecosystem_label"),
                        r.get("ecosystem_description"),
                        r.get("material_uri"),
                        r.get("material_label"),
                        r.get("material_description"),
                        r.get("purpose_uri"),
                        r.get("purpose_label"),
                        r.get("intention_ref_uri"),
                        r.get("resolved_intention_np"),
                        r.get("creator_orcid"),
                        r.get("creator_orcid_uri"),
                        r.get("creator_name"),
                        r.get("template_uri"),
                        r.get("comment"),
                    )
                    for r in samples
                ],
            )

            conn.executemany(
                """
                INSERT INTO microorganisms (
                    nanopub_uri, entity_uri, supersedes_uris, label, strain_id,
                    created_at, taxon_uri, taxon_label, collection_uri,
                    source_ref_uri, resolved_sample_np, sequences_json,
                    cultivation_temp, cultivation_medium, creator_orcid,
                    creator_orcid_uri, creator_name, template_uri, comment
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        r["nanopub_uri"],
                        r.get("entity_uri"),
                        json.dumps(r.get("supersedes_uris", [])),
                        r.get("label"),
                        r.get("strain_id"),
                        r.get("created_at"),
                        r.get("taxon_uri"),
                        r.get("taxon_label"),
                        r.get("collection_uri"),
                        r.get("source_ref_uri"),
                        r.get("resolved_sample_np"),
                        json.dumps(r.get("sequences", [])),
                        r.get("cultivation_temp"),
                        r.get("cultivation_medium"),
                        r.get("creator_orcid"),
                        r.get("creator_orcid_uri"),
                        r.get("creator_name"),
                        r.get("template_uri"),
                        r.get("comment"),
                    )
                    for r in microorganisms
                ],
            )

            conn.executemany(
                """
                INSERT INTO extracts (
                    nanopub_uri, entity_uri, supersedes_uris, label, extract_id,
                    created_at, extract_type_uri, extract_type_label,
                    assay_target_uri, assay_target_label, protocol_uri,
                    storage_uri, storage_label, source_ref_uri,
                    resolved_parent_kind, resolved_parent_np, creator_orcid,
                    creator_orcid_uri, creator_name, template_uri, comment
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        r["nanopub_uri"],
                        r.get("entity_uri"),
                        json.dumps(r.get("supersedes_uris", [])),
                        r.get("label"),
                        r.get("extract_id"),
                        r.get("created_at"),
                        r.get("extract_type_uri"),
                        r.get("extract_type_label"),
                        r.get("assay_target_uri"),
                        r.get("assay_target_label"),
                        r.get("protocol_uri"),
                        r.get("storage_uri"),
                        r.get("storage_label"),
                        r.get("source_ref_uri"),
                        r.get("resolved_parent_kind"),
                        r.get("resolved_parent_np"),
                        r.get("creator_orcid"),
                        r.get("creator_orcid_uri"),
                        r.get("creator_name"),
                        r.get("template_uri"),
                        r.get("comment"),
                    )
                    for r in extracts
                ],
            )

            conn.executemany(
                """
                INSERT INTO dereplications (
                    nanopub_uri, entity_uri, supersedes_uris, label, created_at,
                    compound_iri, compound_label, compound_display_name,
                    compound_description, chebi_id, wikidata_id, pubchem_url,
                    pubchem_cid, structure_image_url, taxon_uri, taxon_label,
                    source_type_uri, source_type_label, msi_level,
                    evidences_json, source_refs_json, reference_doi,
                    creator_orcid, creator_orcid_uri, creator_name,
                    template_uri, comment
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                [
                    (
                        r["nanopub_uri"],
                        r.get("entity_uri"),
                        json.dumps(r.get("supersedes_uris", [])),
                        r.get("label"),
                        r.get("created_at"),
                        r.get("compound_iri"),
                        r.get("compound_label"),
                        r.get("compound_display_name"),
                        r.get("compound_description"),
                        r.get("chebi_id"),
                        r.get("wikidata_id"),
                        r.get("pubchem_url"),
                        r.get("pubchem_cid"),
                        r.get("structure_image_url"),
                        r.get("taxon_uri"),
                        r.get("taxon_label"),
                        r.get("source_type_uri"),
                        r.get("source_type_label"),
                        r.get("msi_level"),
                        json.dumps(r.get("evidences", [])),
                        json.dumps(r.get("source_refs", [])),
                        r.get("reference_doi"),
                        r.get("creator_orcid"),
                        r.get("creator_orcid_uri"),
                        r.get("creator_name"),
                        r.get("template_uri"),
                        r.get("comment"),
                    )
                    for r in dereplications
                ],
            )

    def get_sync_metadata(self) -> dict[str, Any] | None:
        if not self.db_path.exists():
            return None
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)
            row = conn.execute(
                "SELECT synced_at, endpoint, include_drafts, counts_json FROM sync_metadata WHERE id = 1"
            ).fetchone()
            if row is None:
                return None
            return {
                "synced_at": row["synced_at"],
                "endpoint": row["endpoint"],
                "include_drafts": bool(row["include_drafts"]),
                "counts": json.loads(row["counts_json"]),
            }

    def get_sampling_intentions(self) -> list[dict[str, Any]]:
        if not self.db_path.exists():
            return []
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)
            rows = conn.execute(
                "SELECT * FROM sampling_intentions ORDER BY COALESCE(start_date, created_at) DESC"
            ).fetchall()
            out = []
            for row in rows:
                d = _decode_json_fields(
                    row,
                    ("supersedes_uris", "material_uris_json", "purpose_uris_json"),
                )
                d["materials"] = d.pop("material_uris_json")
                d["purposes"] = d.pop("purpose_uris_json")
                out.append(d)
            return out

    def get_samples(
        self,
        *,
        ecosystem_uri: str | None = None,
        year_min: int | None = None,
        year_max: int | None = None,
        orcid: str | None = None,
    ) -> list[dict[str, Any]]:
        if not self.db_path.exists():
            return []
        clauses: list[str] = []
        params: list[Any] = []
        if ecosystem_uri:
            clauses.append("ecosystem_uri = ?")
            params.append(ecosystem_uri)
        if year_min is not None:
            clauses.append("sample_year >= ?")
            params.append(year_min)
        if year_max is not None:
            clauses.append("sample_year <= ?")
            params.append(year_max)
        if orcid:
            clauses.append("creator_orcid = ?")
            params.append(orcid)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)
            rows = conn.execute(
                f"SELECT * FROM samples {where_sql} ORDER BY created_at DESC",
                params,
            ).fetchall()
            return [_decode_json_fields(r, ("supersedes_uris",)) for r in rows]

    def get_sample_filter_options(self) -> dict[str, Any]:
        if not self.db_path.exists():
            return {"ecosystems": [], "years": [], "creators": [], "total_samples": 0}
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)
            total = conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
            ecos = conn.execute(
                """
                SELECT ecosystem_uri, COALESCE(ecosystem_label, 'unknown biome') AS ecosystem_label,
                       COUNT(*) AS cnt
                FROM samples
                WHERE ecosystem_uri IS NOT NULL AND ecosystem_uri != ''
                GROUP BY ecosystem_uri, ecosystem_label
                ORDER BY ecosystem_label COLLATE NOCASE
                """
            ).fetchall()
            years = conn.execute(
                """
                SELECT DISTINCT sample_year
                FROM samples
                WHERE sample_year IS NOT NULL
                ORDER BY sample_year ASC
                """
            ).fetchall()
            creators = conn.execute(
                """
                SELECT creator_orcid,
                       MAX(creator_name) AS creator_name,
                       COUNT(*) AS cnt
                FROM samples
                WHERE creator_orcid IS NOT NULL AND creator_orcid != ''
                GROUP BY creator_orcid
                ORDER BY cnt DESC, creator_orcid ASC
                """
            ).fetchall()
            return {
                "total_samples": total,
                "ecosystems": [dict(r) for r in ecos],
                "years": [r["sample_year"] for r in years],
                "creators": [dict(r) for r in creators],
            }

    def get_microorganisms(self) -> list[dict[str, Any]]:
        if not self.db_path.exists():
            return []
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)
            rows = conn.execute(
                "SELECT * FROM microorganisms ORDER BY created_at DESC"
            ).fetchall()
            out = []
            for row in rows:
                d = _decode_json_fields(row, ("supersedes_uris", "sequences_json"))
                d["sequences"] = d.pop("sequences_json")
                out.append(d)
            return out

    def get_extracts(self) -> list[dict[str, Any]]:
        if not self.db_path.exists():
            return []
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)
            rows = conn.execute(
                "SELECT * FROM extracts ORDER BY created_at DESC"
            ).fetchall()
            return [_decode_json_fields(r, ("supersedes_uris",)) for r in rows]

    def get_dereplications(self) -> list[dict[str, Any]]:
        if not self.db_path.exists():
            return []
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)
            rows = conn.execute(
                "SELECT * FROM dereplications ORDER BY created_at DESC"
            ).fetchall()
            out = []
            for row in rows:
                d = _decode_json_fields(
                    row, ("supersedes_uris", "evidences_json", "source_refs_json")
                )
                d["evidences"] = d.pop("evidences_json")
                d["source_refs"] = d.pop("source_refs_json")
                out.append(d)
            return out
